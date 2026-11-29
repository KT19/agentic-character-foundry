"""Sample vector curves for authored poses."""
from mathutils import Vector


def sample_vector_curve(keys: tuple[tuple[int, tuple[float, float, float]], ...], frame: float) -> Vector:
    """Sample ascending frame keys with continuous velocities and eased endpoints."""
    def velocity(index: int) -> Vector:
        if index in (0, len(keys) - 1):
            return Vector((0, 0, 0))
        prev_frame, before = keys[index - 1]
        next_frame, after = keys[index + 1]
        return (Vector(after) - Vector(before)) / (next_frame - prev_frame)

    for index, ((first, a), (last, b)) in enumerate(zip(keys, keys[1:])):
        if first <= frame <= last:
            duration = last - first
            t = (frame - first) / duration
            # A cubic Bézier with control points derived from the endpoint velocities.
            start, end = Vector(a), Vector(b)
            control_a = start + velocity(index) * (duration / 3)
            control_b = end - velocity(index + 1) * (duration / 3)
            p0 = start.lerp(control_a, t)
            p1 = control_a.lerp(control_b, t)
            p2 = control_b.lerp(end, t)
            return p0.lerp(p1, t).lerp(p1.lerp(p2, t), t)
    raise ValueError(f"Frame {frame} is outside the pose keys")
