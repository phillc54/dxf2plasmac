import math
import pickle
import sys
from datetime import datetime
from itertools import chain as ichain
from pathlib import Path
from typing import cast

import numpy as np
from ezdxf import bbox, edgeminer, edgesmith, transform
from ezdxf.addons import text2path
from ezdxf.addons.mtxpl import MTextExplode
from ezdxf.entities.attrib import Attrib
from ezdxf.entities.lwpolyline import LWPolyline
from ezdxf.entities.polyline import Polyline
from ezdxf.entities.text import Text
from ezdxf.filemanagement import readfile
from ezdxf.groupby import groupby
from ezdxf.lldxf.const import DXFError, DXFStructureError
from ezdxf.math import Matrix44, Vec2, is_point_in_polygon_2d
from ezdxf.path import Path as ezPath
from ezdxf.path import make_path
from qtpy import API_NAME
from shapely import (
    BufferJoinStyle,
    LineString,
    STRtree,
    from_wkb,
    intersection,
    to_wkb,
    union,
)
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.ops import substring

if sys.version_info >= (3, 12):
    from typing import override
else:
    from typing_extensions import override

VERSION = '2.2.0' # Dec 23 2026
EPSILON = 1e-6
JOIN_STYLE = BufferJoinStyle.round # round, mitre, or bevel

class NumpyPickle(pickle.Unpickler):
    ''' allows use of either numpy v1 or v2 in pickle files '''
    @override
    def find_class(self, module, name):
        if module.startswith('numpy._core') and API_NAME == 'PyQt5':
            module = module.replace('numpy._core', 'numpy.core', 1)
        return super().find_class(module, name)

class DXF2Plasmac:
    def __init__(self, units='metric', scribe=False):
        self.units = units
        self.scale = (1.0 / 25.4) if self.units == 'imperial' else 1.0
        self.scribe = scribe
        self.paths = {}
        self.shape_points = {}
        self.scribe_points = {}
        self.scribe_length = 0
        self.spot_points = {}
        self.cut_points = {}
        self.cut_length = 0
        self.sequences = {}
        self.layers = []
        self.ignored = []
        self.collision_geometries = []
        self.dxf_file = ''
        self.loaded_file = '' # indicates a dxf or project is loaded
        self.lead_type = 'arc'
        self.last_cut = (0.0, 0.0)
        self.flattening_distance = 0.01 * self.scale
        self.gap_tolerance = 0.01 * self.scale
        self.lead_length = 3.0 * self.scale
        self.lead_angle = 45
        self.small_hole_dia = 32.0 * self.scale
        self.small_hole_speed = 60
        self.small_hole_type = 0
        self.spot_diameter = 0
        self.kerf = 1.0 * self.scale
        if self.units == 'imperial':
            self.precision = 4
            unit = 'G20 ; units in inches'
            blend = 0.004
        else:
            self.precision = 3
            unit = 'G21 ; units in millimeters'
            blend = 0.1
        self.pre_amble = (
            f"{unit}\n"
            'G40 ; cancel cutter compensation\n'
            'G49 ; cancel tool compensation\n'
            f"G64 P{blend} ; path blending tolerance\n"
            'G80 ; cancel canned cycle\n'
            'G90 ; absolute positioning\n'
            'G92.1 ; cancel G92 offsets\n'
            'G94 ; feed rate = units per minute\n'
            'G97 ; spindle mode = rpm')
        self.post_amble = self.pre_amble
        self.doc = ''
        self.error = ''
        self.warning = []
        self.size = (0.0, 0.0)
        self.material = {}
        self.material_names = []
        self.material_dict = {}

    def _reset(self):
        ''' clear previous file state before loading a new dxf '''
        self.doc = ''
        self.layers = []
        self.paths = {}
        self.sequences = {}
        self.collision_geometries = []
        self.size = (0.0, 0.0)
        self.dxf_file = ''
        self.loaded_file = ''
        self.error = ''
        self.warning = []

    def _open_doc(self, dxf_file):
        ''' open a dxf file '''
        try:
            self.doc = readfile(dxf_file)
        except OSError:
            self.error = 'Not a DXF file or a generic I/O error.'
        except DXFStructureError:
            self.error = 'Invalid or corrupted DXF file.'
        except DXFError as e:
            self.error = f"\n{e}\nWhile attempting to open dxf_file\n"
        except Exception as e:
            self.error = f"{type(e).__name__} opening {dxf_file}\n{e}"

    def reload_file(self):
        ''' reload the current file or project '''
        if self.loaded_file and self.dxf_file:
            self.open_dxf(self.dxf_file)
        elif self.loaded_file and not self.dxf_file:
            self.open_project(self.loaded_file)

    def open_dxf(self, file):
        self._reset()
        self.dxf_file = file
        self.loaded_file = file
        self._open_doc(file)
        if not self.error:
            self._get_paths()
            self._set_external_paths()
            if self.spot_diameter:
                self._set_spotting_paths()
            self.get_points('shape')
            self.get_points('scribe')
            self.get_points('spot')
            self.get_points('cut')

    def open_project(self, file):
        self._reset()
        self.loaded_file = file
        try:
            with open(file, 'rb') as f:
                data = NumpyPickle(f).load()
            self.doc = data['doc']
            self.paths = data['paths']
            self.shape_points = data['shape_points']
            self.spot_points = data['spot_points']
            self.cut_points = data['cut_points']
            self.sequences = data['sequences']
            self.ignored = data['ignored']
            self.layers = data['layers']
            self.size = data['size']
            self.spot_diameter = data['spot_diameter']
            self.small_hole_type = data['small_hole_type']
            self.warning = data.get('warning', [])
            self.collision_geometries = [from_wkb(b) for b in data.get('collision_wkb', [])]
            # scribe did not exist before V1.1.0
            if 'scribe_points' in data:
                self.scribe_points = data['scribe_points']
            else:
                self.scribe_points = {}
                for layer in self.layers:
                    self.sequences[layer]['scribe'] = []
            # self.sequences[layer] 'start' changed to 'cut_start' in V1.3.0
            for layer in self.layers:
                if 'cut_start' in self.sequences[layer]:
                    break
                else:
                    self.sequences[layer]['cut_start'] = {}
                    for cut in self.sequences[layer]['start']:
                        data = self.sequences[layer]['start'][cut]
                        self.sequences[layer]['cut_start'][cut] = {'segment': data, 'coord': 0, 'angle': data}
                    del self.sequences[layer]['start']
            # check for external collisions
            if 'collision_wkb' in data:
                self.warning = data.get('warning', [])
                self.collision_geometries = [
                    from_wkb(b) for b in data['collision_wkb']
                ]
            elif self.cut_points:
                self._resolve_external_collisions()
        except Exception as e:
            self.error = f"{type(e).__name__} opening project {Path(file).name}\n{e}"
            return
        self.dxf_file = ''
        self.loaded_file = file
        self.last_cut = (0.0, 0.0)

    def save_project(self, file):
        self.error = ''
        data = {
            'doc': self.doc,
            'paths': self.paths,
            'shape_points': self.shape_points,
            'scribe_points': self.scribe_points,
            'spot_points': self.spot_points,
            'cut_points': self.cut_points,
            'sequences': self.sequences,
            'ignored': self.ignored,
            'layers': self.layers,
            'size': self.size,
            'spot_diameter': self.spot_diameter,
            'small_hole_type': self.small_hole_type,
            'warning': self.warning,
            'collision_wkb': [to_wkb(g) for g in self.collision_geometries],
        }
        try:
            with open(file, 'wb') as f:
                pickle.dump(data, f)
        except Exception as e:
            self.error = f"{type(e).__name__} saving project {Path().name}\n{e}"

# path gathering ##############################################################
    def _get_paths(self, ):
        ''' load a dxf file, convert entities to paths, and build cut sequences '''
        self._dxf_to_paths()
        for layer in self.layers:
            self.sequences[layer] = {'cut': [], 'scribe': [], 'spot': [], 'cut_start': {}, 'external': {}, 'lead-in': {},}
            for n in self.paths[layer]:
                if layer == 'scribe':
                    if self.scribe:
                        self.sequences[layer]['scribe'].append(n)
                elif layer == 'spot':
                    self.sequences[layer]['spot'].append(n)
                else:
                    self.sequences[layer]['cut'].append(n)
                # circles start at 0 degrees; lines start at segment 0
                self.sequences[layer]['cut_start'][n] = {'segment': 0, 'coord': 0, 'angle': 0}
                self.sequences[layer]['external'][n] = False
                self.sequences[layer]['lead-in'][n] = {
                    'type': self.lead_type,
                    'length': self.lead_length,
                    'angle': self.lead_angle,
                    'valid': True,
                }

    def _dxf_to_paths(self):
        ''' scale geometry, centre at origin, and chain entities into paths '''
        # attempt scaling the dxf file
        # check for inches, feet, millimeters, centimeters, and meters
        # surely no other units for a plasma cut drawing 🤷‍♂️
        scales_m = {4: 1, 5: 10, 6: 1000}
        scales_i = {1: 1, 2: 12}
        u = self.doc.units
        # probably a metric dxf
        if u in [4, 5, 6]:
            scale = scales_m[u] / 25.4 if self.units == 'imperial' else scales_m[u]
        # probably a imperial DXF
        elif u in [1, 2]:
            scale = scales_i[u] if self.units == 'imperial' else 25.4 * scales_i[u]
        # unknown so scale is 1
        else:
           scale = 1
        # rescale if required
        if scale != 1:
            matrix = Matrix44.scale(scale)
            transform.inplace(self.doc.modelspace(), matrix)
        # get extents
        msp = self.doc.modelspace()
        bb = bbox.extents(msp)
        if bb.has_data:
            self.size = (round(bb.size.x, 2), round(bb.size.y, 2))
        # move bounding box to origin
        matrix = Matrix44.translate(bb.extmin[0] / -2, bb.extmin[1] / -2, 0)
        transform.inplace(self.doc.modelspace(), matrix)
        for block in self.doc.blocks:
            if not block.is_any_paperspace:
                transform.inplace(block, matrix)
        # reload modelspace after scaling
        msp = self.doc.modelspace()
        # explode MTEXT into TEXT
        with MTextExplode(msp) as xpl:
            for mtext in list(msp.query('MTEXT')):
                xpl.explode(mtext)
        # convert TEXT into virtual LWPOLYLINES
        virtual_polylines = []
        for text in msp.query('TEXT'):
            if isinstance(text, (Text, Attrib)):
                virtual_polylines.extend(text2path.virtual_entities(text, kind=text2path.Kind.LWPOLYLINES))
        # explode closed virtual LWPOLYLINES into virtual LINE and ARC
        primitives = ichain.from_iterable(
            lwpoly.virtual_entities() for lwpoly in virtual_polylines
        )
        text_edges = list(edgesmith.edges_from_entities_2d(primitives))
        # build a list of layers containing valid entities
        for layer in self.doc.layers:
            if any(e.dxf.layer == layer.dxf.name for e in msp):
                self.layers.append(layer.dxf.name)
            # ensure scribe and spot appear first if they exist
            for layer in ['spot', 'scribe']:
                if layer in self.layers:
                    self.layers.insert(0, self.layers.pop(self.layers.index(layer)))
        # store entities by layer
        entities_by_layer = groupby(msp, dxfattrib='layer')
        for layer in self.layers:
            self.paths[layer] = {}
            layer_entities = entities_by_layer.get(layer, [])
            # process points
            if layer == 'spot':
                points = [e for e in layer_entities if e.dxftype() == 'POINT']
                for n, point in enumerate(points):
                    pos = (point.dxf.location.x, point.dxf.location.y)
                    self.paths[layer][n] = {'cp': pos, 'r': 0}
            # process lines, splines, lwpolylines, polylines, and arcs
            else:
                lines = [e for e in layer_entities if e.dxftype() == 'LINE']
                splines = [e for e in layer_entities if e.dxftype() == 'SPLINE']
                polylines = [e for e in layer_entities if e.dxftype() in ('LWPOLYLINE', 'POLYLINE')]
                arcs = [e for e in layer_entities if e.dxftype() == 'ARC']
                # get edges
                edges = []
                edges.extend(
                    edgesmith.edges_from_entities_2d(lines, gap_tol=self.gap_tolerance)
                )
                edges.extend(
                    edgesmith.edges_from_entities_2d(splines, gap_tol=self.gap_tolerance)
                )
                for polyline in polylines:
                    if isinstance(polyline, (LWPolyline, Polyline)):
                        edges.extend(
                            edgesmith.edges_from_entities_2d(
                                polyline.virtual_entities(), gap_tol=self.gap_tolerance
                                              )
                        )
                for entity in arcs:
                    edge = edgesmith.make_edge_2d(entity)
                    if edge is not None:
                        edges.append(edge)
                # only add text_edges that belong to the current layer
                layer_text_edges = [
                    te for te in text_edges
                    if te.payload and te.payload.dxf.layer == layer
                ]
                edges.extend(layer_text_edges)
                # get all edge chains
                if edges:
                    deposit = edgeminer.Deposit(edges, gap_tol=self.gap_tolerance)
                    chains = edgeminer.find_all_simple_chains(deposit)
                    # make a path from each chain
                    for n, chain in enumerate(chains):
                        path = ezPath()
                        for edge in chain:
                            entity = edge.payload
                            if entity:
                                entity_path = make_path(entity)
                                if edge.is_reverse:
                                    entity_path = entity_path.reversed()
                                if len(path) == 0:
                                    path = entity_path
                                else:
                                    path.append_path(entity_path)
                        # close the path if it is closer than gap_tolerance and not closed
                        if path.start.isclose(path.end, abs_tol=self.gap_tolerance) and not path.is_closed:
                            path.close()
                        self.paths[layer][n] = path
            # process circles
            circles = [e for e in layer_entities if e.dxftype() == 'CIRCLE']
            start = len(self.paths[layer]) - 1
            for n, circle in enumerate(circles):
                self.paths[layer][start + n + 1] = {'cp': circle.dxf.center, 'r': circle.dxf.radius}

    def _set_external_paths(self):
        ''' identify outer contours vs nested internal cutouts '''
        for layer in self.layers:
            if layer in ['scribe', 'spot']:
                continue
            polygons = {}
            for key, path in self.paths[layer].items():
                if isinstance(path, dict): # rough diamond to imitate circles
                    vertices = [Vec2(path['cp'][0]-path['r'], path['cp'][1])]
                    vertices.append(Vec2(path['cp'][0], path['cp'][1]+path['r']))
                    vertices.append(Vec2(path['cp'][0]+path['r'], path['cp'][1]))
                    vertices.append(Vec2(path['cp'][0], path['cp'][1]-path['r']))
                else:
                    vertices = list(path.flattening(distance=self.flattening_distance))
                polygons[key] = [Vec2(v) for v in vertices]
            external_cuts = []
            # check each path to see if it is nested inside any other path
            for key, poly in polygons.items():
                # if a path has no vertices
                if not poly:
                    continue
                # get the first vertex to test for containment
                test_point = poly[0]
                is_nested = False
                for other_key, other_poly in polygons.items():
                    if key == other_key:
                        continue
                    # test if nested
                    if is_point_in_polygon_2d(test_point, other_poly) == 1:
                        is_nested = True
                        break  # it is a inner path, skip to the next one
                # if not nested then it is an outer shape
                if not is_nested:
                    external_cuts.append(key)
            # set external cuts and do them last
            for cut in external_cuts:
                self.sequences[layer]['cut'].remove(cut)
                self.sequences[layer]['cut'].append(cut)
                self.sequences[layer]['external'][cut] = True

    def _set_spotting_paths(self):
        for layer in self.layers:
            if layer in ['scribe', 'spot']:
                return
            first_cut = 0
            for key, path in self.paths[layer].items():
                # only process circles
                if isinstance(path, dict) and path['r'] < self.spot_diameter / 2:
                    self.sequences[layer]['cut'].remove(key)
                    self.sequences[layer]['spot'].append(key)
                    first_cut += 1

    def add_scribe_path(self, layer, cut):
        if cut in self.sequences[layer]['cut']:
            self.sequences[layer]['cut'].remove(cut)
            self.sequences[layer]['scribe'].append(cut)

    def remove_scribe_path(self, layer, cut):
        if cut in self.sequences[layer]['scribe']:
            self.sequences[layer]['scribe'].remove(cut)
            self.sequences[layer]['cut'].insert(cut, cut)

# changes #####################################################################
    def toggle_side(self, layer, cut):
        self.sequences[layer]['external'][cut] = not self.sequences[layer]['external'][cut]
        self.sequences[layer]['cut_start'][cut] = {'segment': 0, 'coord': 0, 'angle': 0}
        self.sequences[layer]['lead-in'][cut]['type'] = self.lead_type
        self.get_points('cut')

    def toggle_lead(self, layer, cut):
        self.sequences[layer]['cut_start'][cut] = {'segment': 0, 'coord': 0, 'angle': 0}
        if self.sequences[layer]['lead-in'][cut]['type'] == 'line':
            self.sequences[layer]['lead-in'][cut]['type'] = 'arc'
        else:
            self.sequences[layer]['lead-in'][cut]['type'] = 'line'
        self.get_points('cut')

    def change_lead_in_angle(self, layer, cut, angle):
        self.sequences[layer]['lead-in'][cut]['angle'] = angle
        self.get_points('cut')

    def change_lead_in_length(self, layer, cut, length):
        self.sequences[layer]['lead-in'][cut]['length'] = length
        self.get_points('cut')

    def change_cut_sequence(self, mode, layer, cut, sequence):
        self.sequences[layer][mode].remove(cut)
        self.sequences[layer][mode].insert(sequence - 1, cut)
        self.get_points(mode)
        # needed because last spot point may change
        if mode == 'spot':
            self.get_points('cut')

    def change_cut_start_angle(self,mode, layer, cut, angle):
        self.sequences[layer]['cut_start'][cut] = {'segment': 0, 'coord': 0, 'angle': angle}
        self.get_points(mode)

    def change_cut_start_position(self, mode, layer, cut, segment, pos):
        if mode == 'scribe':
            last_segment = next(reversed(self.scribe_points[layer][cut]))
        else:
            last_segment = next(reversed(self.cut_points[layer][cut]))
        if int(segment) == last_segment:
            segment = self.sequences[layer]['cut_start'][cut]['segment']
        self.sequences[layer]['cut_start'][cut] = {'segment': segment, 'coord': pos, 'angle': 0}
        self.get_points(mode)

    def change_spot_size(self, spot):
        self.spot_diameter = spot
        if self.loaded_file:
            for layer in self.layers:
                if layer == 'spot':
                    continue
                # clear existing spotting list
                for cut in self.sequences[layer]['spot']:
                    self.sequences[layer]['cut'].insert(cut, cut)
                self.sequences[layer]['spot'] = []
            # get new spotting list
            self._set_spotting_paths()
            self.get_points('spot')
            self.get_points('cut')

    def change_kerf_width(self, kerf):
        try:
            self.kerf = float(kerf)
            if self.loaded_file:
                self.get_points('cut', True)
        except ValueError:
            pass

    def change_scribe(self, state, layer, cut):
        if state:
            self.sequences[layer]['cut'].remove(cut)
            self.sequences[layer]['scribe'].append(cut)
        else:
            self.sequences[layer]['scribe'].remove(cut)
            self.sequences[layer]['cut'].insert(cut, cut)
        self.get_points('scribe')
        self.get_points('spot')
        self.get_points('cut')

# point gathering #############################################################
    def get_points(self, mode: str, reset=False):
        self.error = ''
        self.warning = []
        points = {}
        length = 0
        if mode == 'scribe':
            self.scribe_length = 0
        elif mode ==  'cut':
            self.cut_length = 0
        last_cut = (0.0, 0.0)
        if mode == 'spot' and self.scribe_points:
            ll = next(reversed(self.scribe_points)) # last layer
            lc = next(reversed(self.scribe_points[ll])) # last cut
            ls = 2 # last segment
            last_cut = self.scribe_points[ll][lc][ls]['end']
        elif mode == 'cut' and self.spot_points:
            ll = next(reversed(self.spot_points)) # last layer
            lc = next(reversed(self.spot_points[ll])) # last cut
            ls = 2 # last segment
            last_cut = self.spot_points[ll][lc][ls]['cp']
        for layer in self.layers:
            if layer in self.ignored:
                continue
            if mode == 'scribe':
                paths = self.sequences[layer]['scribe']
                if not paths: continue
            elif mode == 'spot':
                paths = self.sequences[layer]['spot']
                if not paths: continue
            elif mode == 'cut':
                paths = self.sequences[layer]['cut']
                if not paths: continue
            else:
                paths = self.sequences[layer]['scribe'] + self.sequences[layer]['spot'] + self.sequences[layer]['cut']
                if not paths: continue
            points[layer] = {}
            for n in paths:
                points[layer][n], last_cut, length, warning, error = self._path_to_points(mode, self.paths[layer][n], layer, n, last_cut, reset)
                self.warning.extend(warning)
                self.error = error
                if length:
                    if mode == 'scribe':
                        self.scribe_length += length
                    elif mode == 'cut':
                        self.cut_length += length
        if mode == 'scribe':
            self.scribe_points = points
        elif mode == 'spot':
            self.spot_points = points
        elif mode == 'cut':
            self.cut_points = points
            self._resolve_external_collisions()
        else:
            self.shape_points = points

    def _path_to_points(self, mode, path, layer, path_num, last_cut, reset=False):
        external_cut = self.sequences[layer]['external'][path_num]
        offset = float(self.kerf) / 2 if external_cut else float(self.kerf) / -2
        l_length = self.sequences[layer]['lead-in'][path_num]['length']
        l_angle = self.sequences[layer]['lead-in'][path_num]['angle']
        arc_lead = self.sequences[layer]['lead-in'][path_num]['type'] == 'arc'
        points_dict = {}
        length = 0
        error = ''
        warning = []
        # circles
        if isinstance(path, dict):
            # circle center point
            xc = path['cp'][0]
            yc = path['cp'][1]
            # spot this hole
            if mode == 'scribe':
                r = path['r']
                # start angle
                ang = self.sequences[layer]['cut_start'][path_num]['angle']
                # circle start point
                xs = xc + r * math.cos(math.radians(ang))
                ys = yc + r * math.sin(math.radians(ang))
                # write points
                points_dict[0] = {'seg': 0, 'start': last_cut, 'end': (xs, ys)}
                points_dict[1] = {'seg': 1}
                points_dict[2] = {'seg': 2, 'start': (xs, ys), 'end': (xs, ys), 'cp': (xc, yc), 'r': r, 'g': 3}
                self.sequences[layer]['lead-in'][path_num]['type'] = 'line'
            elif mode == 'spot':
                r = 0.5 * self.scale
                points_dict[0] = {'seg': 0, 'start': last_cut, 'end': (xc, yc)}
                points_dict[1] = {'seg': 1, 'start': (xc, yc), 'end': (xc, yc)}
                points_dict[2] = {'seg': 2, 'start': (xc, yc), 'end': (xc, yc), 'cp': (xc, yc), 'r': r, 'g': 0}
                self.sequences[layer]['lead-in'][path_num]['type'] = 'line'
            # cut path
            elif mode == 'cut':
                # base angle for lead-ins
                ang = self.sequences[layer]['cut_start'][path_num]['angle']
                # set radius to cut path rather than shape
                r = path['r'] + offset
                # lead-in cannot be greater than radius
                ll = min(l_length, r)
                # external is clockwise
                g = 2 if external_cut else 3
                # lead-ins are counter clockwise
                lg = 3
                # circle start point
                xs = xc + r * math.cos(math.radians(ang))
                ys = yc + r * math.sin(math.radians(ang))
                # small internal hole
                if r < self.small_hole_dia / 2 and not external_cut:
                    # leadin start
                    xl = xs - ll * math.cos(math.radians(ang))
                    yl = ys - ll * math.sin(math.radians(ang))
                    # write points
                    points_dict[0] = {'seg': 0, 'start': last_cut, 'end': (xl, yl)}
                    points_dict[1] = {'seg': 1, 'start': (xl, yl), 'end': (xs, ys)}
                    points_dict[2] = {'seg': 2, 'start': (xs, ys), 'end': (xs, ys), 'cp': (xc, yc), 'r': r, 'g': g}
                    self.sequences[layer]['lead-in'][path_num]['type'] = 'line'
                # standard hole
                else:
                    # get radius for correct lead-in length
                    lr = 2 * ll / math.pi
                    # angle from circle center to arc lead-in center
                    lead_center_angle = ang if external_cut else 180 + ang
                    # angle from arc lead-in center to arc lead-in start
                    lead_start_angle = 90 + ang if external_cut else 270 + ang
                    # lead-in center point
                    lead_cp_x = xs + lr * math.cos(math.radians(lead_center_angle))
                    lead_cp_y = ys + lr  * math.sin(math.radians(lead_center_angle))
                    if arc_lead:
                        # leadin start point
                        lead_start_x = lead_cp_x + lr * math.cos(math.radians(lead_start_angle))
                        lead_start_y = lead_cp_y + lr  * math.sin(math.radians(lead_start_angle))
                    else:
                        # angle from circle start to line lead-in start
                        a = 90 + ang - l_angle if external_cut else 270 + ang - l_angle
                        # lead-in start point
                        lead_start_x = xs + l_length * math.cos(math.radians(a))
                        lead_start_y = ys + l_length * math.sin(math.radians(a))
                    # write points
                    points_dict[0] = {'seg': 0, 'start': last_cut, 'end': (lead_start_x, lead_start_y)}
                    points_dict[1] = {'seg': 1, 'start': (lead_start_x, lead_start_y), 'end': (xs, ys)}
                    if arc_lead:
                        arc_data = {'cp': (lead_cp_x, lead_cp_y), 'r': lr, 'sa': lead_start_angle, 'e': 90, 'g': lg}
                        points_dict[1].update(arc_data)
                    points_dict[2] = {'seg': 2, 'start': (xs, ys), 'end': (xs, ys), 'cp': (xc, yc), 'r': r, 'g': g}
            # shape or scribe path
            else:
                r = path['r']
                # write points
                points_dict[0] = {'seg': 0}
                points_dict[1] = {'seg': 1}
                points_dict[2] = {'seg': 2, 'start': (xc + r, yc), 'end': (xc + r, yc), 'cp': (xc, yc), 'r': r}
            if mode in ['cut', 'scribe']:
                length = math.pi * 2 * r
        # lines
        else:
            # these are to keep pyright quiet
            lxc, lyc, lsa, lr = 0.0, 0.0, 0.0, 0.0
            # create list of vertexes
            vertices = list(path.flattening(distance=self.flattening_distance))
            # offset every vertex and set cut direction if this is a closed cut
            if mode == 'cut' and path.is_closed:
                poly = Polygon(vertices).buffer(0)
                offset_poly = cast(Polygon | MultiPolygon, poly.buffer(offset, join_style=JOIN_STYLE))
                if offset_poly.is_empty:
                    warning.append(f"Shape {path_num} is too constricted to offset")
                    return None
                # cater for Polygon or MultPolygon if shape squeezed enough to break into parts
                polys = [offset_poly] if isinstance(offset_poly, Polygon) else list(offset_poly.geoms)# type: ignore
                # check if kerf width too large
                if len(polys) > 1:
                    error = 'Shape has been cropped,\n\nTry a smaller kerf width'
                # use only the largest result
                largest = max(polys, key=lambda p: p.area)
                vertices = list(largest.exterior.coords)
            # set counter clockwise and internal as the default
            if not external_cut:
                vertices.reverse()
            if mode in ['cut', 'scribe']:
                length = self.vertices_length(vertices, path.is_closed)
            # create list of segments, empty points at 0 and 1 to account for rapid and lead-in
            segments = [[], []]
            for n, v in enumerate(vertices):
                if n < len(vertices) - 1:
                    segments.append([v, vertices[n + 1]])
            seg_list = list(range(len(segments)))
            s_list = []
            # if mode == 'cut':
            if mode in ['cut', 'scribe']:
                idx = 0 if reset else self.sequences[layer]['cut_start'][path_num]['segment']
                self.sequences[layer]['lead-in'][path_num]['valid'] = True
                idx = min(idx, len(segments)-1) # ensure we are not on the added part segment
                if idx==0:
                    default = True # use default start segment
                    idx=2
                else:
                    default = False # use custom start segment
                if path.is_closed:
                    # these are to keep pyright quiet
                    xs, ys, xm, ym, lxs, lys = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
                    # radius for arc leadin
                    lr = 2 * l_length / math.pi
                    # offset for line leadin
                    ll = l_length * math.sin(math.radians(l_angle)) #self.lead_angle))
                    # base offset distance
                    offset = lr if arc_lead else ll
                    # offset = l_length * math.sin(math.radians(45))
                    # loop until leadin fits
                    force = False
                    center_g = Point(0.0, 0.0)
                    while 1:
                        # segment start point
                        xs = segments[idx][0][0]
                        ys = segments[idx][0][1]
                        # segment end point
                        xe = segments[idx][1][0]
                        ye = segments[idx][1][1]
                        # if change cut_start position requested
                        if self.sequences[layer]['cut_start'][path_num]['coord']:
                            pos = self.sequences[layer]['cut_start'][path_num]['coord']
                            xm = pos[0]
                            ym = pos[1]
                        # segment mid point
                        else:
                            xm = (xs + xe) / 2
                            ym = (ys + ye) / 2
                        if mode == 'scribe':
                            break
                        # segment angle
                        ang = math.atan2(ye - ys, xe - xs) % (2 * math.pi)
                        # set lead-in to geograhic center
                        if force:
                            if ang < 0:
                                ang = math.pi * 2 + ang
                            ang_ls = math.atan2(ym - center_g.y, xm - center_g.x) % (2 * math.pi)
                            diff = math.degrees((ang - ang_ls) % (2 * math.pi))
                            # lead-in angle needs to be 90 or less
                            if diff > 90:
                                idx += 1
                                if idx >= len(segments):
                                    # fallback to a short perpendicular stub inside the shape
                                    lxs = xm + (l_length * 0.25) * math.cos(ang + math.radians(90))
                                    lys = ym + (l_length * 0.25) * math.sin(ang + math.radians(90))
                                    len_l = math.sqrt((xm-lxs)**2 + (ym-lys)**2)
                                    self.sequences[layer]['lead-in'][path_num]['length'] = len_l
                                    self.sequences[layer]['lead-in'][path_num]['angle'] = int(diff)
                                    self.sequences[layer]['lead-in'][path_num]['valid'] = False
                                    warning.append(f"Layer '{layer}': cut {path_num} lead-in changed")
                                    break
                                continue
                            # set the new lead-in
                            else:
                                lxs = center_g.x
                                lys = center_g.y
                                len_l = math.sqrt((xm-lxs)**2 + (ym-lys)**2)
                                self.sequences[layer]['lead-in'][path_num]['length'] = len_l
                                self.sequences[layer]['lead-in'][path_num]['angle'] = int(diff)
                                self.sequences[layer]['lead-in'][path_num]['valid'] = False
                                warning.append(f"Layer '{layer}': cut {path_num} lead-in changed")
                                break
                        # get arc lead-in points
                        elif arc_lead:
                            # lead-in center
                            lxc = xm + lr * math.cos(ang+math.radians(90))
                            lyc = ym + lr * math.sin(ang+math.radians(90))
                            # lead-in start
                            lxs = lxc - lr * math.cos(ang)
                            lys = lyc - lr * math.sin(ang)
                            # lead-in start angle
                            lsa = math.degrees(math.atan2(lys-lyc, lxs-lxc)  % (2 * math.pi))
                        # get line lead-in points
                        else:
                            # lead-in start
                            lxs = xm + l_length * math.cos(ang+math.radians(180 - l_angle))
                            lys = ym + l_length * math.sin(ang+math.radians(180 - l_angle))
                        # attempt to ensure the lead-in start is:
                        #   inside the cut for an internal cut
                        #   outside the cut for an external cut
                        if default and not force:
                            poly_v = Polygon(vertices)
                            # o = offset * 0.95 if external_cut else offset * -0.95
                            o = offset * 0.8 if external_cut else offset * -0.8
                            leadin_poly: Polygon | MultiPolygon = poly_v.buffer(o, join_style=JOIN_STYLE)
                            side = -1 if external_cut else 1
                            valid = False
                            # some small shapes may be split
                            if isinstance(leadin_poly, MultiPolygon):
                                polys = [geom for geom in leadin_poly.geoms]
                            else:
                                polys = [leadin_poly]
                            for poly in polys:
                                # check leadin start distance from cut
                                leadins_poly = [Vec2(x, y) for x, y in poly.exterior.coords]
                                if is_point_in_polygon_2d(Vec2(lxs, lys), leadins_poly) == side:
                                    self.sequences[layer]['cut_start'][path_num] = {'segment': idx, 'coord': 0, 'angle': 0}
                                    valid = True
                                    break
                            # valid lead-in so complete the cut
                            if valid:
                                break
                            idx += 1
                            # could not fit the lead-in so:
                            #  if arc try as line
                            #  if line doesn't fit set start at geographical center
                            if idx >= len(segments):
                                idx = 2
                                if arc_lead:
                                    arc_lead = False
                                    self.sequences[layer]['lead-in'][path_num]['type'] = 'line'
                                    continue
                                force = True
                                # center_g = poly_v.centroid
                                center_g = poly_v.representative_point()
                        else:
                            break
                    if mode == 'scribe':
                        segments[0] = [last_cut, (xm, ym)]
                        segments[1] = [(xm, ym), (xm, ym)]
                    else:
                        segments[0] = [last_cut, (lxs, lys)]
                        segments[1] = [(lxs, lys), (xm, ym)]
                    segments[idx][0] = (xm, ym)
                    segments.append([(xs, ys), (xm, ym)])
                else:
                    segments[0] = [last_cut, (segments[2][0][0], segments[2][0][1])]
                    self.sequences[layer]['cut_start'][path_num] = idx
                s1 = seg_list[:2] # first two are rapid and lead-in
                s2 = seg_list[idx:] # from index to end
                s3 = seg_list[2:idx] # from beginning to index
                s_list = s1 + s2 + s3
                if path.is_closed:
                    s_list.append(len(s_list))
            # add line points to the points dict
            lst = s_list if mode in ['cut', 'scribe'] else seg_list
            for n, s in enumerate(lst):
                if segments[s]:
                    points_dict[n] = {
                        'seg': s,
                        'start': (segments[s][0][0], segments[s][0][1]),
                        'end': (segments[s][1][0], segments[s][1][1])
                    }
                    if mode == 'cut' and s == 1 and arc_lead:
                        points_dict[n]['cp'] = (lxc, lyc)
                        points_dict[n]['r'] = lr
                        points_dict[n]['sa'] = lsa
                        points_dict[n]['e'] = 90.0
                        points_dict[n]['g'] = 3
                else:
                    points_dict[n] = {'seg': s}
        last_cut = points_dict[len(points_dict)-1]['end']
        last_cut = (last_cut[0], last_cut[1])
        if error:
            warning = []
        return points_dict, last_cut, length, warning, error

    def vertices_length(self, vertices, closed):
        pts = [Vec2(v) for v in vertices]
        if len(pts) < 2:
            return 0.0
        total = sum(pts[i].distance(pts[i + 1]) for i in range(len(pts) - 1))
        if closed:
            total += pts[-1].distance(pts[0])
        return total

# collision stuff #############################################################
# the collision stuff was done with a lot of assistance from Gemini

    def _lead_in_to_linestring(self, lead_seg):
        ''' converts a points_dict lead-in entry to a shapely linestring '''
        start = lead_seg['start']
        end = lead_seg['end']
        if 'cp' not in lead_seg:
            return LineString([start, end])
        cx, cy = lead_seg['cp']
        r = lead_seg['r']
        sa = math.radians(lead_seg['sa'])
        sweep = math.radians(lead_seg['e'])
        clockwise = (lead_seg['g'] == 2)
        ea = sa - sweep if clockwise else sa + sweep
        num_pts = max(12, math.ceil((abs(sweep) * r) / max(self.flattening_distance, 0.05 * self.scale)))
        angles = np.linspace(sa, ea, num_pts + 1)
        coords = np.column_stack((cx + r * np.cos(angles), cy + r * np.sin(angles)))
        coords[0] = start
        coords[-1] = end
        return LineString(coords)

    def _build_collision_environment(self):
        ''' builds shapely geometries for all cut paths and finished parts '''
        kerf_r = float(self.kerf) / 2.0
        env = []  # list of (layer, cut_id, seq, part_poly, swept_cut_poly)
        for layer in self.layers:
            if layer in self.ignored:
                continue
            for seq, cut_id in enumerate(self.sequences[layer]['cut']):
                path = self.paths[layer][cut_id]
                pts_dict = self.cut_points.get(layer, {}).get(cut_id)
                if not pts_dict:
                    continue
                if isinstance(path, dict):
                    part_poly = Point(path['cp']).buffer(path['r'], quad_segs=32)
                    offset_r = path['r'] + (kerf_r if self.sequences[layer]['external'][cut_id] else -kerf_r)
                    cut_line = Point(path['cp']).buffer(max(offset_r, 0.001 * self.scale), quad_segs=32).exterior
                else:
                    raw_verts = list(path.flattening(distance=self.flattening_distance))
                    if path.is_closed and len(raw_verts) >= 3:
                        part_poly = Polygon(raw_verts).buffer(0)
                        if part_poly.is_empty:
                            part_poly = LineString(raw_verts).buffer(0.01 * self.scale)
                    else:
                        part_poly = LineString(raw_verts).buffer(0.01 * self.scale)
                    cut_coords = [pts_dict[s]['start'] for s in sorted(pts_dict) if s >= 2 and 'start' in pts_dict[s]]
                    if cut_coords:
                        cut_coords.append(pts_dict[max(pts_dict)]['end'])
                    cut_line = LineString(cut_coords) if len(cut_coords) >= 2 else part_poly.exterior
                swept_cut = cut_line.buffer(kerf_r, cap_style='round', join_style='round')
                env.append((layer, cut_id, seq, part_poly, swept_cut))
        return env

    def _check_lead_hazard(self, layer, cut_id, seq, pts_dict, env, part_tree, cut_tree):
        ''' returns (hazard_polygon, reason_string) if the lead-in collides '''
        if 1 not in pts_dict or 'start' not in pts_dict[1]:
            return None, ''
        kerf_r = float(self.kerf) / 2.0
        pierce_r = float(self.kerf) * 2.0  # extra clearance for pierce crater
        lead_line = self._lead_in_to_linestring(pts_dict[1])
        if lead_line.length <= 0.02 * self.scale:
            return None, ''
        swept_lead = lead_line.buffer(kerf_r, cap_style='round', join_style='round')
        pierce_zone = Point(lead_line.coords[0]).buffer(pierce_r)
        full_hazard = union(swept_lead, pierce_zone)
        # trim end slightly so normal connection to own offset path doesn't trigger self-hit
        trim_dist = min(lead_line.length * 0.5, kerf_r + 0.02 * self.scale)
        trimmed_lead = substring(lead_line, 0.0, lead_line.length - trim_dist)
        trimmed_hazard = union(trimmed_lead.buffer(kerf_r, cap_style='round'), pierce_zone)
        # check against all finished parts
        for idx in part_tree.query(full_hazard, predicate='intersects'):
            t_layer, t_id, t_seq, t_poly, _ = env[idx]
            if t_layer == layer and t_id == cut_id:
                if trimmed_hazard.intersects(t_poly):
                    # add 1 for human consumption
                    return full_hazard, f"Layer '{layer}': cut {seq+1}: external lead-in gouges own part"
            else:
                if full_hazard.intersects(t_poly):
                    # add 1 for human consumption
                    return full_hazard, f"Layer '{layer}': cut {seq+1} lead-in collides with cut {t_seq+1}"
        # check against other kerf cut paths (prevents plasmac arc-voltage / thc faults)
        for idx in cut_tree.query(trimmed_hazard, predicate='intersects'):
            t_layer, t_id, t_seq, _, t_swept_cut = env[idx]
            if not (t_layer == layer and t_id == cut_id) and trimmed_hazard.intersects(t_swept_cut):
                # add 1 for human consumption
                return full_hazard, f"Layer '{layer}': cut {seq+1}: lead-in crosses cut {t_seq+1}"
        return None, ''

    def _resolve_external_collisions(self):
        ''' relocates colliding external lead-ins and flags remaining lead-in or cut-path collisions '''
        self.collision_geometries = []
        invalid_cuts = []
        env = self._build_collision_environment()
        if not env:
            return
        part_tree = STRtree([item[3] for item in env])
        cut_tree = STRtree([item[4] for item in env])
        # check external cut-to-cut path collisions (kerf paths overlapping)
        checked_cut_pairs = set()
        for i, (layer_a, id_a, seq_a, _, swept_a) in enumerate(env):
            if not self.sequences[layer_a]['external'][id_a]:
                continue
            for j in cut_tree.query(swept_a, predicate='intersects'):
                if i == j:
                    continue
                pair = tuple(sorted((i, j)))
                if pair in checked_cut_pairs:
                    continue
                checked_cut_pairs.add(pair)
                layer_b, id_b, seq_b, _, swept_b = env[j]
                overlap = intersection(swept_a, swept_b)
                if not overlap.is_empty and overlap.area > EPSILON * (self.scale ** 2):
                    # add 1 for human consumption
                    self.warning.append(f"Layer '{layer_a}': cut {seq_a+1} collides with cut {seq_b+1}")
                    self.collision_geometries.append(overlap)
                    invalid_cuts.extend([[layer_a, id_a], [layer_b, id_b]])
        # check and auto-relocate external lead-ins
        for layer, cut_id, seq, _, _ in env:
            if not self.sequences[layer]['external'][cut_id]:
                continue
            pts_dict = self.cut_points[layer][cut_id]
            hazard, reason = self._check_lead_hazard(layer, cut_id, seq, pts_dict, env, part_tree, cut_tree)
            if hazard is None:
                continue
            path = self.paths[layer][cut_id]
            orig_start = dict(self.sequences[layer]['cut_start'][cut_id])
            orig_lead = dict(self.sequences[layer]['lead-in'][cut_id])
            prev_cut_end = pts_dict[0]['start']
            resolved = False
            if isinstance(path, dict):
                candidates = [{'segment': 0, 'coord': 0, 'angle': a} for a in range(0, 360, 15)]
            else:
                num_segs = len(pts_dict)
                candidates = [{'segment': s, 'coord': 0, 'angle': 0} for s in range(2, num_segs)]
            for cand in candidates:
                self.sequences[layer]['cut_start'][cut_id] = cand
                self.sequences[layer]['lead-in'][cut_id] = dict(orig_lead)
                test_pts, _, _, _, err = self._path_to_points('cut', path, layer, cut_id, prev_cut_end, reset=False)
                if err or not test_pts:
                    continue
                test_hazard, _ = self._check_lead_hazard(layer, cut_id, seq, test_pts, env, part_tree, cut_tree)
                if test_hazard is None:
                    self.cut_points[layer][cut_id] = test_pts
                    resolved = True
                    break
            if not resolved:
                self.sequences[layer]['cut_start'][cut_id] = orig_start
                self.sequences[layer]['lead-in'][cut_id] = orig_lead
                self.cut_points[layer][cut_id], _, _, _, _ = self._path_to_points('cut', path, layer, cut_id, prev_cut_end, reset=False)
                self.warning.append(reason)
                self.collision_geometries.append(hazard)
        for invalid in invalid_cuts:
            self.sequences[invalid[0]]['lead-in'][invalid[1]]['valid'] = False
        self._rechain_rapids('cut')

    def _rechain_rapids(self, mode):
        ''' updates rapid start/end coordinates after lead-in relocation '''
        pts_map = self.cut_points if mode == 'cut' else self.scribe_points
        last_pt = (0.0, 0.0)
        if mode == 'cut' and self.spot_points:
            ll = next(reversed(self.spot_points))
            lc = next(reversed(self.spot_points[ll]))
            last_pt = self.spot_points[ll][lc][2]['cp']
        for layer in self.layers:
            if layer in self.ignored:
                continue
            for cut_id in self.sequences[layer][mode]:
                p_dict = pts_map.get(layer, {}).get(cut_id)
                if not p_dict:
                    continue
                p_dict[0]['start'] = last_pt
                # p_dict[0]['end'] = p_dict[1]['start']
                if 1 in p_dict and 'start' in p_dict[1]:
                    p_dict[0]['end'] = p_dict[1]['start']
                elif 2 in p_dict and 'start' in p_dict[2]:
                    p_dict[0]['end'] = p_dict[2]['start']
                last_pt = p_dict[max(p_dict)]['end']

# gcode stuff #################################################################
    def write_gcode(self, gcode_file: str):
        self.error = ''
        self.warning = []
        suffix = 'in' if self.units == 'imperial' else 'mm'
        gcode = [f"; {Path(gcode_file).name} by dxf2plasmac"]
        gcode.append(f"; {str(datetime.now()).rsplit(':', 1)[0]}")
        gcode.append('')
        gcode.append('; Statistics **********************************')
        gcode.append('')
        gcode.append('; Preamble ************************************')
        if '\\n' in self.pre_amble:
            code = self.pre_amble.split('\\n')
            gcode.extend(code)
        else:
            gcode.append(f"{self.pre_amble}")
        gcode.append('')
        if self.scribe_points:
            code, scribes = self.get_cut_code('scribe', self.scribe_points)
            gcode.extend(code)
            gcode.insert(4, f"; {scribes} {'scribe' if scribes == 1 else 'scribes'} = {self.scribe_length:,.0f} {suffix}")
        if self.spot_points:
            code, spots = self.get_spot_code()
            gcode.extend(code)
            gcode.insert(4, f"; {spots} {'spot' if spots == 1 else 'spots'}")
        if self.cut_points:
            code, cuts = self.get_cut_code('cut', self.cut_points)
            gcode.extend(code)
            gcode.insert(4, f"; {cuts} {'cut' if cuts == 1 else 'cuts'} = {self.cut_length:,.0f} {suffix}")
        gcode.append('; Postamble ***********************************')
        if '\\n' in self.post_amble:
            code = self.post_amble.split('\\n')
            gcode.extend(code)
        else:
            gcode.append(f"{self.post_amble}")
        gcode.append('')
        if self.small_hole_type:
            gcode.append('#<holes> = 0 ; disable hole sensing\n')
        gcode.append('M30')
        try:
            with open(gcode_file, 'w') as f:
                _ = f.write('\n'.join(gcode))
        except Exception as e:
            self.error = f"{type(e).__name__} writing gcode file {Path(gcode_file).name} \n{e}"

    def get_cut_code(self, mode, point_dict):
        code = []
        cuts = 0
        tool = '$1' if mode == 'scribe' else '$0'
        for layer in self.layers:
            if layer not in self.ignored:
                for cut in self.sequences[layer][mode]:
                    segments = [p for p in point_dict[layer][cut]]
                    for segment in segments:
                        point = point_dict[layer][cut][segment]
                        if 'start' not in point or (segment == 1 and mode == 'scribe'):
                            continue
                        if segment == 0:
                            cuts += 1
                            code.append(f"; {mode.capitalize()} number {cuts}")
                        # circles
                        if 'cp' in point:
                            i = point['cp'][0] - point['start'][0]
                            j = point['cp'][1] - point['start'][1]
                            code.append(f"G0{point['g']}" +
                                f" X{point['end'][0]:.{self.precision}f}" +
                                f" Y{point['end'][1]:.{self.precision}f}" +
                                f" I{i:.{self.precision}f}" +
                                f" J{j:.{self.precision}f}"
                            )
                        # lines
                        else:
                            cmd = 'G00' if segment == 0 else 'G01'
                            post = ' ; rapid to start' if segment == 0 else ''
                            code.append(f"{cmd}" +
                                f" X{point['end'][0]:.{self.precision}f}" +
                                f" Y{point['end'][1]:.{self.precision}f}" +
                                f"{post}"
                            )
                        if segment == 0:
                            code.append(f"M03 {tool} S1 ; start {mode}")
                    code.append(f"M05 {tool} ; stop {mode}\n")
        if code:
            if mode == 'scribe':
                code.insert(0, 'G43 H0 ; apply offsets for scribe\n')
                code.insert(0, 'T1 M6 ; select scribe tool')
                code.insert(0, 'F#<_hal[plasmac.cut-feed-rate]> ; set scribing feed rate\n')
                code.insert(0, '; Begin Scribing ******************************')
                code.append('T0 M6 ; select torch tool')
                code.append('G43 H0 ; apply offsets for torch\n')
            else:
                code.insert(0, 'F#<_hal[plasmac.cut-feed-rate]> ; set cutting feed rate\n')
                if self.small_hole_type:
                    code.insert(0, f"#<h_velocity> = {self.small_hole_speed} ; small hole velocity = {self.small_hole_speed}%")
                    code.insert(0, f"#<h_diameter> = {self.small_hole_dia} ; small hole diameter")
                    code.insert(0, f"#<holes> = {self.small_hole_type} ; reduce velocity  for small holes\n")
                material = (
                    f"(o=0, "
                      f"nu={self.material['nu']}, "
                      f"na={self.material['na']}, "
                      f"ph={self.material['ph']}, "
                      f"pd={self.material['pd']}, "
                      f"ch={self.material['ch']}, "
                      f"fr={self.material['fr']}, "
                      f"kw={self.material['kw']})"
                )
                code.insert(0, f"{material}\n")
                code.insert(0, '; configure a temporary material')
                code.insert(0, '; Begin Cutting *******************************')
        return code, cuts

    def get_spot_code(self):
        code = []
        spots = 0
        for layer in self.layers:
            if layer not in self.ignored:
                for index, cut in enumerate(self.sequences[layer]['spot']):
                    points = self.spot_points[layer][cut]
                    code.append(f"; Spot number {index + 1}")
                    code.append('G00' +
                        f" X{points[0]['end'][0]:.{self.precision}f}" +
                        f" Y{points[0]['end'][1]:.{self.precision}f}" +
                        ' ; rapid to start'
                    )
                    code.append('M03 $2 S1 ; start spot')
                    code.append(f"G01 X{round(points[0]['end'][0], self.precision) + 0.000001} F99999; tiny fast move")
                    code.append('M05 $2 ; stop spot\n')
                    spots += 1
        if code:
            code.insert(0, '; Begin Spotting ******************************')
        return code, spots

# material handling ###########################################################
    def load_materials(self, file):
        self.error = ''
        self.warning = []
        try:
            with open(file, 'r') as f:
                materials = f.readlines()
            temp = {}
            material = 0
            for line in materials:
                if line.startswith('[MATERIAL_NUMBER_'):
                    material = line.rsplit('_', 1)[1].strip().strip(']')
                    temp[material] = {'NUM': material}
                elif line.startswith('NAME'):
                    temp[material]['NAME'] = line.split('=')[1].strip()
                elif line.startswith('KERF_WIDTH'):
                    temp[material]['KERF_WIDTH'] = line.split('=')[1].strip()
                elif line.startswith('THC'):
                    temp[material]['THC'] = line.split('=')[1].strip()
                elif line.startswith('PIERCE_HEIGHT'):
                    temp[material]['PIERCE_HEIGHT'] = line.split('=')[1].strip()
                elif line.startswith('PIERCE_DELAY'):
                    temp[material]['PIERCE_DELAY'] = line.split('=')[1].strip()
                elif line.startswith('PUDDLE_JUMP_HEIGHT'):
                    temp[material]['PUDDLE_JUMP_HEIGHT'] = line.split('=')[1].strip()
                elif line.startswith('PUDDLE_JUMP_DELAY'):
                    temp[material]['PUDDLE_JUMP_DELAY'] = line.split('=')[1].strip()
                elif line.startswith('CUT_HEIGHT'):
                    temp[material]['CUT_HEIGHT'] = line.split('=')[1].strip()
                elif line.startswith('CUT_SPEED'):
                    temp[material]['CUT_SPEED'] = line.split('=')[1].strip()
                elif line.startswith('CUT_AMPS'):
                    temp[material]['CUT_AMPS'] = line.split('=')[1].strip()
                elif line.startswith('CUT_VOLTS'):
                    temp[material]['CUT_VOLTS'] = line.split('=')[1].strip()
                elif line.startswith('PAUSE_AT_END'):
                    temp[material]['PAUSE_AT_END'] = line.split('=')[1].strip()
                elif line.startswith('GAS_PRESSURE'):
                    temp[material]['GAS_PRESSURE'] = line.split('=')[1].strip()
                elif line.startswith('CUT_MODE'):
                    temp[material]['CUT_MODE'] = line.split('=')[1].strip()
            self.material_names = [f"{o}:  {temp[o]['NAME']}" for o in temp]
            self.material_dict = dict(sorted(temp.items()))
            self.select_material(self.material_names[0][0])
        except Exception as e:
            self.error = f"{type(e).__name__} loading material file {Path(file).name}\n{e}"

    def select_material(self, material):
        self.material['nu'] = self.material_dict[material]['NUM']
        self.material['na'] = self.material_dict[material]['NAME']
        self.material['ph'] = self.material_dict[material]['PIERCE_HEIGHT']
        self.material['pd'] = self.material_dict[material]['PIERCE_DELAY']
        self.material['ch'] = self.material_dict[material]['CUT_HEIGHT']
        self.material['fr'] = self.material_dict[material]['CUT_SPEED']
        self.material['kw'] = self.material_dict[material]['KERF_WIDTH']
        self.kerf = float(self.material['kw'])
        if self.loaded_file:
            self.get_points('scribe')
            self.get_points('spot')
            self.get_points('cut')

    def float_2(self, var):
        ''' only used for debug prints '''
        if isinstance(var, float):
            return round(var, 2)
        elif isinstance(var, dict):
            return {k: self.float_2(v) for k, v in var.items()}
        elif isinstance(var, list | tuple):
            return [self.float_2(i) for i in var]
        return var
