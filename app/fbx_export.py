"""Blender background FBX export of the solved camera and optional sparse geometry."""
import bpy
import numpy as np
from pathlib import Path
import tempfile


def markers(cloud,size):
    source=cloud.data
    coords=np.empty((len(source.vertices),3),np.float32)
    source.vertices.foreach_get('co',coords.ravel())
    colors=np.empty((len(coords),4),np.float32)
    source.color_attributes['Color'].data.foreach_get('color',colors.ravel())
    offsets=np.array([[1,1,1],[-1,-1,1],[-1,1,-1],[1,-1,-1]])*size/2
    vertices=(coords[:,None,:]+offsets).reshape(-1,3)
    faces=(np.arange(len(coords))[:,None,None]*4+np.array([[0,2,1],[0,1,3],[0,3,2],[1,2,3]])).reshape(-1,3)
    mesh=bpy.data.meshes.new('Point markers')
    mesh.from_pydata(vertices.tolist(),[],faces.tolist());mesh.update()
    attr=mesh.color_attributes.new(name='Color',type='FLOAT_COLOR',domain='POINT')
    attr.data.foreach_set('color',np.repeat(colors,4,axis=0).ravel())
    cloud.data=mesh


def export_camera(cam,cloud,root,options,output):
    bpy.ops.object.select_all(action='DESELECT')
    root.select_set(True);cam.select_set(True)
    if options['mode']!='none':
        if not cloud.data.vertices:raise ValueError('This reconstruction has no sparse points.')
        if options['mode']=='markers':markers(cloud,options['size'])
        cloud.select_set(True)
    bpy.context.view_layer.objects.active=cam
    bpy.context.view_layer.update()
    path=Path(output)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        dest=Path(temp)/path.name
        result=bpy.ops.export_scene.fbx(filepath=str(dest),use_selection=True,
            object_types={'EMPTY','CAMERA','MESH'},axis_up='Z',axis_forward='-Y',
            bake_anim=True,bake_anim_use_all_actions=False,bake_anim_use_nla_strips=False,
            bake_anim_step=1.,bake_anim_simplify_factor=0.,colors_type='LINEAR')
        if 'FINISHED' not in result or not dest.is_file():raise RuntimeError('FBX export failed')
        dest.replace(path)
