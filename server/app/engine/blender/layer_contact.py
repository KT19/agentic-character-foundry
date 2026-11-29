"""Apply one-way clearance between ordered clothing layers."""
import bpy


OFFSET_ATTRIBUTE = "clothing_layer_offset"


class GeometryGraph:
    """Build a geometry modifier with typed socket connections."""

    def __init__(self, name):
        self.tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
        for direction in ("INPUT", "OUTPUT"):
            self.tree.interface.new_socket(name="Geometry", in_out=direction, socket_type="NodeSocketGeometry")

    def connect(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def add(self, kind, **inputs):
        node = self.tree.nodes.new(kind)
        for name, value in inputs.items():
            self.connect(node.inputs[name.replace("_", " ")], value)
        return node

    def vector(self, operation, first, second=None, *, factor=None):
        node = self.add("ShaderNodeVectorMath")
        node.operation = operation
        self.connect(node.inputs[0], first)
        if second is not None:
            self.connect(node.inputs[1], second)
        if factor is not None:
            self.connect(node.inputs["Scale"], factor)
        return node.outputs["Value" if operation == "DOT_PRODUCT" else "Vector"]

    def scalar(self, operation, first, second):
        node = self.add("ShaderNodeMath")
        node.operation = operation
        for socket, value in zip(node.inputs, (first, second)):
            self.connect(socket, value)
        return node.outputs[0]

    def relative(self, obj):
        info = self.add("GeometryNodeObjectInfo", Object=obj)
        info.transform_space = "RELATIVE"
        return info.outputs


    def shell_direction(self, axis, matrix, position):
        if axis is not None:
            direction = self.add("FunctionNodeTransformDirection", Direction=axis, Transform=matrix)
            return self.vector("NORMALIZE", direction.outputs[0])
        inverse = self.add("FunctionNodeInvertMatrix", Matrix=matrix).outputs[0]
        local = self.add("FunctionNodeTransformPoint", Vector=position, Transform=inverse).outputs[0]
        height = self.add("ShaderNodeSeparateXYZ", Vector=local).outputs["Z"]
        center = self.add("ShaderNodeCombineXYZ", Z=height).outputs[0]
        point = self.add("FunctionNodeTransformPoint", Vector=center, Transform=matrix).outputs[0]
        return self.vector("NORMALIZE", self.vector("SUBTRACT", position, point))

    def clearance(self, colliders, position, outward, vertical, reach, gap, probes, scale, limit=None):
        """Return the nonnegative displacement along the contact direction."""
        inward = self.vector("SCALE", outward, factor=-1.0)
        tangent = self.vector("CROSS_PRODUCT", vertical, outward)
        start = self.vector("ADD", position, self.vector("SCALE", outward, factor=reach))
        displacement = 0.0
        for dz, side in probes:
            origin = start
            for axis, distance in ((vertical, dz), (tangent, side)):
                if distance:
                    origin = self.vector("ADD", origin, self.vector("SCALE", axis, factor=distance * scale))
            hit = self.add("GeometryNodeRaycast", Target_Geometry=colliders, Source_Position=origin,
                           Ray_Direction=inward, Ray_Length=reach + gap)
            distance = self.scalar("SUBTRACT", reach + gap, hit.outputs["Hit Distance"])
            pos_dist = self.scalar("MAXIMUM", 0.0, distance)
            valid = hit.outputs["Is Hit"]
            if limit is not None:
                # Smooth C0/C1 falloff instead of a hard LESS_THAN cliff (prevents frame-to-frame chattering!)
                clamped_dist = self.scalar("MINIMUM", pos_dist, limit)
                falloff_num = self.scalar("SUBTRACT", limit * 1.6, pos_dist)
                falloff_raw = self.scalar("DIVIDE", falloff_num, max(1e-5, limit * 0.6))
                near_w = self.scalar("MINIMUM", 1.0, self.scalar("MAXIMUM", 0.0, falloff_raw))
                front = self.vector("DOT_PRODUCT", hit.outputs["Hit Normal"], outward)
                facing_raw = self.scalar("DIVIDE", self.scalar("SUBTRACT", front, 0.05), 0.25)
                facing_w = self.scalar("MINIMUM", 1.0, self.scalar("MAXIMUM", 0.0, facing_raw))
                pos_dist = self.scalar("MULTIPLY", clamped_dist, self.scalar("MULTIPLY", near_w, facing_w))
            required = self.add("GeometryNodeSwitch")
            required.input_type = "FLOAT"
            self.connect(required.inputs["Switch"], valid)
            self.connect(required.inputs["True"], pos_dist)
            displacement = self.scalar("MAXIMUM", displacement, required.outputs[0])
        return displacement


def build_attachment(name, source):
    """Transfer the contact field to a lining or an attached ornament."""
    graph = GeometryGraph(name)
    add, vector, tree = graph.add, graph.vector, graph.tree
    geometry = add("NodeGroupInput").outputs[0]
    subdivided = add("GeometryNodeSubdivideMesh", Mesh=geometry, Level=1).outputs[0]
    # Transfer the panel's displacement to its lining and trim in the
    # pre-contact pose, keeping the thickness and attachments together.
    panel = add("GeometryNodeObjectInfo", Object=source)
    panel.transform_space = "RELATIVE"
    attribute = add("GeometryNodeInputNamedAttribute", Name=OFFSET_ATTRIBUTE)
    attribute.data_type = "FLOAT_VECTOR"
    displacement = add("FunctionNodeTransformDirection", Direction=attribute.outputs["Attribute"],
                       Transform=panel.outputs["Transform"]).outputs[0]
    unsolved = add("GeometryNodeSetPosition", Geometry=panel.outputs["Geometry"],
                   Offset=vector("SCALE", displacement, factor=-1)).outputs[0]
    sample = add("GeometryNodeSampleNearestSurface")
    sample.data_type = "FLOAT_VECTOR"
    tree.links.new(unsolved, sample.inputs["Mesh"])
    tree.links.new(displacement, sample.inputs["Value"])
    result = add("GeometryNodeSetPosition", Geometry=subdivided, Offset=sample.outputs["Value"]).outputs[0]
    add("NodeGroupOutput", Geometry=result)
    return tree


def build_lining(name, source, lining, rig, axis, thickness):
    """Derive a lining from the solved cloth surface with a fixed material thickness."""
    graph = GeometryGraph(name)
    add = graph.add
    surface = graph.relative(source)["Geometry"]
    reference = graph.relative(rig)["Transform"]
    outward = graph.shell_direction(axis, reference, add("GeometryNodeInputPosition").outputs[0])
    offset = graph.vector("SCALE", outward, factor=-thickness)
    lining_surface = add("GeometryNodeSetPosition", Geometry=surface, Offset=offset).outputs[0]
    flipped = add("GeometryNodeFlipFaces", Mesh=lining_surface).outputs[0]
    uv_name = source.data.uv_layers.active.name

    def uv_bounds(mesh):
        coords = [loop.uv for loop in mesh.data.uv_layers.active.data]
        return tuple(min(uv[i] for uv in coords) for i in (0, 1)), tuple(max(uv[i] for uv in coords) for i in (0, 1))

    source_min, source_max = uv_bounds(source)
    target_min, target_max = uv_bounds(lining)
    scale = tuple((b - a) / (d - c)
                  for a, b, c, d in zip(target_min, target_max, source_min, source_max))
    translate = tuple(a - b * m for a, b, m in zip(target_min, source_min, scale))
    uv = add("GeometryNodeInputNamedAttribute", Name=uv_name)
    uv.data_type = "FLOAT_VECTOR"
    mapped = graph.vector("ADD", graph.vector("MULTIPLY", uv.outputs["Attribute"], (*scale, 1)),
                          (*translate, 0))
    store = add("GeometryNodeStoreNamedAttribute", Geometry=flipped, Name=uv_name)
    store.data_type = "FLOAT2"
    store.domain = "CORNER"
    graph.connect(store.inputs["Value"], mapped)
    mapped_lining = add("GeometryNodeSetMaterial", Geometry=store.outputs[0], Material=lining.data.materials[0])
    add("NodeGroupOutput", Geometry=mapped_lining.outputs[0])
    return graph.tree


def build_contact(name, *, rig, blockers, scale, gap, axis=None, rigid_proxy=None, centerline=None, local_limit=None, subdivisions=1):
    """Project onto one-sided constraints, optionally accepting only nearby outward-facing hits."""
    graph = GeometryGraph(name)
    add, vector, scalar, tree = graph.add, graph.vector, graph.scalar, graph.tree
    geometry = add("NodeGroupInput").outputs[0]
    subdivided = add("GeometryNodeSubdivideMesh", Mesh=geometry, Level=subdivisions).outputs[0]
    collider = add("GeometryNodeJoinGeometry")
    for obj in blockers:
        info = add("GeometryNodeObjectInfo", Object=obj)
        info.transform_space = "RELATIVE"
        tree.links.new(info.outputs["Geometry"], collider.inputs[0])

    position = add("GeometryNodeInputPosition").outputs[0]
    reference = add("GeometryNodeObjectInfo", Object=rig)
    reference.transform_space = "RELATIVE"
    matrix = reference.outputs["Transform"]
    if centerline is not None:
        proximity = add("GeometryNodeProximity")
        proximity.target_element = "EDGES"
        graph.connect(proximity.inputs[0], graph.relative(centerline)["Geometry"])
        outward = vector("NORMALIZE", vector("SUBTRACT", position, proximity.outputs["Position"]))
    else:
        outward = graph.shell_direction(axis, matrix, position)
    vertical = vector("SUBTRACT",
                      add("FunctionNodeTransformPoint", Vector=(0, 0, 1), Transform=matrix).outputs[0],
                      add("FunctionNodeTransformPoint", Vector=(0, 0, 0), Transform=matrix).outputs[0])
    reach = local_limit if local_limit is not None else scale * (.16 if centerline is not None else 1.0)
    sampling = scale * (.35 if centerline is not None else 1.0)
    probes = ((0, 0), (.025, 0), (-.025, 0), (0, .016), (0, -.016))
    if local_limit is not None:
        probes = ((0, 0),)
    displacement = graph.clearance(collider.outputs[0], position, outward, vertical, reach, gap, probes, sampling, local_limit)

    if rigid_proxy is not None:
        stats = add("GeometryNodeAttributeStatistic", Geometry=graph.relative(rigid_proxy)["Geometry"])
        stats.data_type = "FLOAT"
        graph.connect(stats.inputs["Attribute"], displacement)
        offset = vector("SCALE", outward, factor=stats.outputs["Max"])
        output = add("GeometryNodeSetPosition", Geometry=geometry, Offset=offset).outputs[0]
        add("NodeGroupOutput", Geometry=output)
        return tree

    blur = add("GeometryNodeBlurAttribute")
    blur.data_type = "FLOAT"
    blur.inputs["Iterations"].default_value = 5
    tree.links.new(displacement, blur.inputs["Value"])
    offset = vector("SCALE", outward, factor=scalar("MAXIMUM", displacement, blur.outputs["Value"]))
    store = add("GeometryNodeStoreNamedAttribute", Geometry=subdivided, Name=OFFSET_ATTRIBUTE)
    store.data_type = "FLOAT_VECTOR"
    tree.links.new(offset, store.inputs["Value"])
    output = add("GeometryNodeSetPosition", Geometry=store.outputs[0], Offset=offset).outputs[0]
    add("NodeGroupOutput", Geometry=output)
    return tree
