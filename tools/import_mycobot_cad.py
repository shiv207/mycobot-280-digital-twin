"""Convert Elephant Robotics' ROS Noetic Jetson Nano assembly to a browser GLB."""

import argparse
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import trimesh


COLLADA = {"d": "http://www.collada.org/2005/11/COLLADASchema"}
URDF = "mycobot_280_jn.urdf"


def origin(element):
    coordinates = element.find("origin").attrib
    xyz = [float(number) for number in coordinates["xyz"].split()]
    rpy = [float(number) for number in coordinates["rpy"].split()]
    matrix = trimesh.transformations.euler_matrix(*rpy)
    matrix[:3, 3] = xyz
    return matrix


def mesh_from_dae(path):
    root = ET.parse(path)
    units = float(root.find("d:asset/d:unit", COLLADA).get("meter"))
    if root.findtext("d:asset/d:up_axis", namespaces=COLLADA) != "Z_UP":
        raise ValueError("Unexpected COLLADA coordinate system in " + str(path))

    # The studio supplies its own materials. Some source meshes have unresolved
    # material IDs or refer to a texture elsewhere in the ROS package.
    for geometry in root.findall(".//d:instance_geometry", COLLADA):
        binding = geometry.find("d:bind_material", COLLADA)
        if binding is not None:
            geometry.remove(binding)
    scene = trimesh.load_scene(BytesIO(ET.tostring(root.getroot())), file_type="dae")
    mesh = scene.to_geometry()
    mesh.apply_scale(units)
    mesh.visual = trimesh.visual.ColorVisuals()
    mesh.merge_vertices(merge_tex=True, merge_norm=True)
    reduced = mesh.simplify_quadric_decimation(percent=0.64)
    return trimesh.graph.smooth_shade(reduced, angle=np.radians(25), facet_minarea=None)


def build_model(source):
    robot = ET.parse(source / URDF).getroot()
    joints = {joint.find("child").get("link"): joint for joint in robot.findall("joint")}
    result = trimesh.Scene()
    result.graph.update(
        frame_to="ros_z_up",
        matrix=trimesh.transformations.rotation_matrix(-np.pi / 2, (1, 0, 0)),
    )
    axis_number = 0
    for link in robot.findall("link"):
        name = link.get("name")
        parent = "ros_z_up"
        joint = joints.get(name)
        if joint is not None:
            parent = joint.find("parent").get("link")
            if joint.get("type") == "revolute":
                if [float(value) for value in joint.find("axis").get("xyz").split()] != [0, 0, 1]:
                    raise ValueError("Unexpected servo axis for " + name)
                axis_number += 1
                frame = f"J{axis_number}_origin"
                result.graph.update(frame_to=frame, frame_from=parent, matrix=origin(joint))
                parent = frame
                frame = f"J{axis_number}"
                result.graph.update(frame_to=frame, frame_from=parent, matrix=np.eye(4))
                parent = frame
        link_origin = origin(joint) if joint is not None and joint.get("type") == "fixed" else np.eye(4)
        result.graph.update(frame_to=name, frame_from=parent, matrix=link_origin)
        visual = link.find("visual")
        filename = Path(visual.find("geometry/mesh").get("filename")).name
        mesh = mesh_from_dae(source / filename)
        result.add_geometry(mesh, node_name=name + "_visual", geom_name=filename, parent_node_name=name,
                            transform=origin(visual))
    if axis_number != 6:
        raise ValueError("Expected six revolute joints.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Vendor directory containing the URDF and its DAE meshes.")
    parser.add_argument("output", type=Path, help="Destination .glb file.")
    args = parser.parse_args()
    model = build_model(args.source)
    args.output.write_bytes(trimesh.exchange.gltf.export_glb(model, include_normals=True))


if __name__ == "__main__":
    main()
