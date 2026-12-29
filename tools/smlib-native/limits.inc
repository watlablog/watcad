// Limits belong to the feature, not its profile. Resolve a plane against the
// BRep immediately before the sweep, even if the operation consumes that face.
using LimitPlanes = std::array<std::optional<Frame>, 2>;

const char* limit_name(size_t side) { return side ? "Second Limit: " : "First Limit: "; }

template <typename Source>
LimitPlanes resolve_limits(const py::dict& feature, const Source& source, py::dict& resolved)
{
    LimitPlanes limits;
    for (size_t side = 0; side < 2; ++side)
    {
        if (side && !feature.contains("second_limit")) break;
        const auto data = side ? feature["second_limit"].cast<py::dict>() : feature;
        if (!data.contains("limit_plane")) continue;
        const auto ref = data["limit_plane"].cast<py::dict>();
        try
        {
            auto* body = ref.contains("feature") ? source(ref["feature"].cast<long>()) : nullptr;
            limits[side] = resolve_frame(ref, body);
        }
        catch (const std::exception&)
        {
            throw std::runtime_error(std::string(limit_name(side)) +
                "The plane is invalid, missing or ambiguous. Select an earlier plane or planar face.");
        }
        resolved[side ? "second" : "first"] = frame_dict(*limits[side]);
    }
    return limits;
}

struct LinearSpan
{
    double length = 0.;
    bool trim = false;
};

LinearSpan linear_span(const py::dict& data, const std::optional<Frame>& plane, SmBrep* material,
                       const Frame& sketch, const py::list& entities, Point direction)
{
    if (data["through_all"].cast<bool>())
    {
        if (plane) throw std::runtime_error("Choose either Through All or To Plane.");
        if (!material) throw std::runtime_error("Through All requires a subtractive Pocket in a solid.");
        return {through_length(material, sketch, direction)};
    }
    if (!plane)
    {
        const auto length = data["length"].cast<double>();
        if (length <= 0. || !std::isfinite(length))
            throw std::runtime_error("Enter a positive length.");
        return {length};
    }
    const Point normal = unit(plane->n());
    const double speed = dot(direction, normal);
    if (std::abs(speed) <= kAngleTol)
        throw std::runtime_error("The direction is parallel to the limit plane.");
    // Project onto the direction of travel in the plane normal's coordinates.
    // Positive distance to the plane is required on every complete contour.
    const auto [low, high] = profile_range(sketch, entities, plane->o, mul(normal, -1./speed));
    if (low <= kDistanceTol)
        throw std::runtime_error(high < -kDistanceTol ?
            "The plane is on the opposite side. Reverse the direction or select another plane." :
            "The plane touches or crosses the profile. Select a plane beyond the entire profile.");
    // A parallel plane is an ordinary sweep. Overshoot tilted caps so a
    // tangential contact at the farthest vertex cannot create a sliver.
    if (high - low <= 1.e-9) return {high};
    return {high + std::max(1., .01 * high), true};
}

// Intersect only the sweep tool with the inward half-space. Its side walls
// were already tagged from their original profile, including circles/arcs.
// The cutter is centred on the projected bounds and spans a full diagonal
// beyond the section so no finite cutter edge can be imprinted on the tool.
void trim_cap(SmBrep* tool, const Frame& plane, Point outward, long id, long role, long copy_index)
{
    const auto n = mul(unit(plane.n()), dot(plane.n(), outward) > 0 ? 1. : -1.);
    SmPoint3d low, high;
    check(SmApiBrepBoundingBox(tool, TRUE, low, high), "Reading sweep limits");
    const auto diagonal = sub(xyz(high), xyz(low));
    const auto half = std::sqrt(dot(diagonal, diagonal)) + 1.;
    const auto center = mul(add(xyz(high), xyz(low)), .5);
    const auto origin = sub(center, mul(n, dot(sub(center, plane.o), n)));
    const auto u = unit(plane.u);
    SmBrep* raw = nullptr;
    const auto created = SmApiCreateBox(SmVector3d(-half,-half,-half), 2*half, 2*half, half, raw);
    BrepOwner cutter(raw);
    check(created, "Creating limit cutter");
    check(SmApiTransform(raw, SmAxis2Placement(pt(origin), vec(u), vec(cross(n,u)))), "Placing limit cutter");
    SmBrep* result = nullptr;
    const auto status = SmApiBooleanIntersection(tool, raw, result);
    if (status == SM_SUCCESS) cutter.release();
    check(status, "Trimming to plane");
    if (result != tool) throw std::runtime_error("Unexpected Boolean ownership.");
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(tool, faces), "Reading trimmed faces");
    bool found = false;
    for (auto* face : faces)
    {
        SmPoint3d p;
        SmVector3d normal;
        if (!face->GetSurface()->IsPlanar(1.e-6, &p, &normal)) continue;
        const auto tilt = cross(unit(xyz(normal)), n);
        if (dot(tilt, tilt) > kAngleTol*kAngleTol ||
            std::abs(dot(sub(xyz(p), origin), n)) > kDistanceTol) continue;
        tag_face(tool, face, id, role, copy_index);
        found = true;
    }
    if (!found) throw std::runtime_error("The sweep could not be trimmed to the chosen plane.");
}
