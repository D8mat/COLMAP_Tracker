import sys,unittest,copy
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from scene_geometry import floor_snap_position,transform_matrix,mesh_geometry,identity_transform
class FloorSnapTests(unittest.TestCase):
    def test_world_floor_for_rotated_scaled_parent_and_objects(self):
        for kind in ['Cube','Cone']:
            for rotation in [[0,0,0],[35,80,-20],[180,0,0]]:
                for root in [identity_transform(),dict(position=[3,-4,7],rotation=[50,-25,70],scale=2.3)]:
                    obj=dict(kind=kind,position=[2,3,-8],rotation=rotation,scale=1.7)
                    before=copy.deepcopy(obj);a=transform_matrix(root)@transform_matrix(obj)
                    obj['position']=floor_snap_position(obj,root,1.25)
                    b=transform_matrix(root)@transform_matrix(obj)
                    verts,_=mesh_geometry(kind);world=verts@b[:3,:3].T+b[:3,3]
                    self.assertAlmostEqual(world[:,2].min(),1.25)
                    np.testing.assert_allclose(a[:2,3],b[:2,3]);np.testing.assert_allclose(a[:3,:3],b[:3,:3])
                    self.assertEqual(obj['rotation'],before['rotation']);self.assertEqual(obj['scale'],before['scale'])
                    np.testing.assert_allclose(floor_snap_position(obj,root,1.25),obj['position'])
    def test_downward_cone_tip_and_cube_bottom(self):
        for kind,z in [('Cone',0.),('Cube',2.)]:
            obj=dict(kind=kind,position=[1,2,7],rotation=[0,0,0],scale=2.)
            self.assertEqual(floor_snap_position(obj,identity_transform(),0),[1.,2.,z])
if __name__=='__main__':unittest.main()
