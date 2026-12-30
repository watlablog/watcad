#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <SmApiBrep.h>
#include <SmApiCurves.h>
#include <SmApiGeneral.h>
#include <SmApiImportExport.h>
#include <SmApiIntersectors.h>
#include <SmApiPrimitives.h>
#include <SmApiQueries.h>
#include <SmApiTrimmedSurfaces.h>
#include <SmAssertArray.h>
#include <SmAttribute.h>
#include <SmAxis2Placement.h>
#include <SmBSplineCurve.h>
#include <SmBSplineSurface.h>
#include <SmBrep.h>
#include <SmCopyBrepMap.h>
#include <SmCurve.h>
#include <SmCylinder.h>
#include <SmEdge.h>
#include <SmEdgeuse.h>
#include <SmFace.h>
#include <SmFaceuse.h>
#include <SmFilletExecutive.h>
#include <SmFilletStandardSolver.h>
#include <SmPointClass.h>
#include <SmPoly.h>
#include <SmRegion.h>
#include <SmShape.h>
#include <SmShell.h>
#include <SmSphere.h>
#include <SmSurface.h>
#include <SmTopologySolver.h>
#include <SmTorus.h>
#include <SmLine.h>
#include <SmVertex.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <unordered_map>
#ifdef _WIN32
#include <cerrno>
#include <fcntl.h>
#include <io.h>
#include <random>
#include <share.h>
#include <sys/stat.h>
#else
#include <unistd.h>
#endif
#include <vector>

#include "identifiers.h"

namespace py = pybind11;
namespace
{
using Point = std::array<double, 3>;
using BrepOwner = std::unique_ptr<SmBrep>;
const std::array<Point, 4> centers = {{{10, 10, 0}, {10, 50, 0}, {90, 10, 0}, {90, 50, 0}}};

void check(SmStatus status, const char* call)
{
    if (status != SM_SUCCESS)
        throw std::runtime_error(std::string(call) + " failed, SmStatus=" + std::to_string(status));
}

template<class T> Point xyz(const T& point) { return {point.x, point.y, point.z}; }

BrepOwner create_plate(int holes)
{
    if (holes != 0 && holes != 1 && holes != 4)
        throw py::value_error("hole_count must be 0, 1, or 4");
    SmBrep* raw = nullptr;
    const auto status = SmApiCreateBox(SmVector3d(0, 0, 0), 100, 60, 10, raw);
    BrepOwner plate(raw);
    check(status, "SmApiCreateBox");
    for (int i = 0; i < holes; ++i)
    {
        const auto& c = centers[i];
        SmBrep* tool_raw = nullptr;
        const auto tool_status = SmApiCreateCylinder(SmVector3d(c[0], c[1], -1), 3, 12, tool_raw);
        BrepOwner tool(tool_raw);
        check(tool_status, "SmApiCreateCylinder");
        SmBrep* result = nullptr;
        const auto cut_status = SmApiBooleanDifference(plate.get(), tool.get(), result);
        // This overload deletes the cutter only on success and returns A in
        // place. Never replace A's existing owner with an owner of its alias.
        if (cut_status == SM_SUCCESS)
            tool.release();
        check(cut_status, "SmApiBooleanDifference");
        if (result != plate.get())
            throw std::runtime_error("Unexpected Boolean result ownership");
    }
    return plate;
}

py::dict measure(SmBrep* brep)
{
    SmBoolean manifold = FALSE;
    check(SmApiBrepIsManifoldSolid(brep, manifold), "SmApiBrepIsManifoldSolid");
    long solids = 0, voids = 0;
    check(SmApiBrepMaterialCensus(brep, solids, voids), "SmApiBrepMaterialCensus");
    double area = 0, volume = 0, mass = 0;
    SmPoint3d centroid, minimum, maximum;
    SmVector3d moments, products;
    check(SmApiBrepBoundingBox(brep, TRUE, minimum, maximum), "SmApiBrepBoundingBox");
    // Integrate once near the solid to avoid cancellation on distant parts.
    // SMLib returns raw (yz, zx, xy) products, not signed tensor entries.
    const SmPoint3d origin = minimum + (maximum - minimum) * .5;
    check(SmApiBrepComputeMassProperties(brep, 1e-7, 1.0, origin,
        area, volume, mass, centroid, moments, products), "SmApiBrepComputeMassProperties");
    const auto d = centroid - origin;
    std::array<Point, 3> inertia{};
    for (int i = 0; i < 3; ++i)
    {
        const int j = (i + 1) % 3, k = (i + 2) % 3;
        inertia[i][i] = moments[i] - mass * (d[j] * d[j] + d[k] * d[k]);
        inertia[j][k] = inertia[k][j] = mass * d[j] * d[k] - products[i];
    }
    SmAssertArray reports;
    const bool valid = brep->AssertValid(&reports, SM_LEVEL_2, SM_WALK);
    py::dict result;
    result["volume"] = volume;
    result["area"] = area;
    result["centroid"] = xyz(centroid);
    result["inertia"] = inertia;
    result["bounds"] = std::array<Point, 2>{xyz(minimum), xyz(maximum)};
    result["manifold"] = bool(manifold);
    result["solid_count"] = solids;
    result["void_count"] = voids;
    result["valid"] = valid;
    result["validity_failure_count"] = reports.GetSize();
    result["face_count"] = brep->GetNumFaces();
    return result;
}

py::list point_samples(SmBrep* brep)
{
    py::list result;
    std::vector<Point> positions(centers.begin(), centers.end());
    positions.push_back({50, 30, 0}); // Material control, distant from each hole.
    for (const auto& position : positions)
        for (double z : {1.0, 5.0, 9.0})
        {
            SmPointClassification classification;
            const SmPoint3d p(position[0], position[1], z);
            check(brep->Point3DClassify(p, SmZoneTol3d(1e-6), FALSE, classification), "Point3DClassify");
            if (classification.GetPointClass() != SM_PC_REGION || !classification.GetObject())
                throw std::runtime_error("Point3DClassify returned no containing region");
            const auto* region = static_cast<const SmRegion*>(classification.GetObject());
            py::dict entry;
            entry["point"] = xyz(p);
            entry["material"] = !bool(region->IsVoid());
            result.append(entry);
        }
    return result;
}

py::list section(SmBrep* brep)
{
    SmTArray<SmCurve*> curves;
    const auto status = SmApiIntersectBrepWithPlane(brep, SmVector3d(0, 0, 5), SmVector3d(0, 0, 1), curves);
    std::vector<std::unique_ptr<SmCurve>> owners;
    for (SmCurve* curve : curves)
        owners.emplace_back(curve);
    check(status, "SmApiIntersectBrepWithPlane");
    py::list result;
    for (const auto& curve : owners)
    {
        const auto interval = curve->GetNaturalInterval();
        std::vector<Point> points;
        for (int i = 0; i <= 128; ++i)
        {
            SmPoint3d p;
            const double t = interval.GetMin() + (interval.GetMax() - interval.GetMin()) * i / 128.0;
            check(curve->EvaluatePoint(t, p), "SmCurve::EvaluatePoint");
            points.push_back(xyz(p));
        }
        result.append(py::cast(points));
    }
    return result;
}

// Classify the original BRep edges in boundary tessellation order. Closed
// curves such as a hole rim may be sharp even though they have no corners.
void edge_metadata(py::dict& mesh, const SmTArray<SmEdge*>& edges,
                   std::vector<SmVertex*>* ordered_vertices)
{
    constexpr double angle_tol_deg = 1e-4;
    std::vector<bool> seams, tangents;
    std::vector<Point> corners;
    std::unordered_map<SmVertex*, const SmEdge*> first;
    for (const auto* edge : edges)
    {
        const bool seam = edge->IsSeam();
        const bool tangent = !seam && edge->IsTangentEdge(angle_tol_deg);
        seams.push_back(seam);
        tangents.push_back(tangent);
        // Keep sharp corners first, in the order used by earlier Parts.
        if (edge->IsClosed() || seam || tangent)
            continue;
        for (auto* vertex : {edge->GetStartVertex(), edge->GetEndVertex()})
        {
            auto [it, inserted] = first.emplace(vertex, edge);
            if (inserted || !it->second || vertex->AreEdgesTangent(it->second, edge, angle_tol_deg))
                continue;
            corners.push_back(xyz(vertex->GetPoint()));
            if (ordered_vertices) ordered_vertices->push_back(vertex);
            it->second = nullptr; // Already emitted, even if more edges meet here.
        }
    }
    mesh["sharp_corner_count"] = corners.size();
    // A round ends at a real vertex even when its arc meets a line
    // tangentially. Include joins along fillet rails as well. Never use
    // tessellation samples, a seam alone, or a collinear line split.
    for (const auto* edge : edges)
    {
        if (edge->IsSeam() || edge->IsClosed() || edge->GetCurve()->IsLinear(1e-6))
            continue;
        for (auto* vertex : {edge->GetStartVertex(), edge->GetEndVertex()})
        {
            auto it = first.find(vertex);
            if (it != first.end() && !it->second) continue;
            SmTArray<SmEdge*> adjacent;
            vertex->GetEdges(adjacent);
            bool joined = false;
            for (const auto* other : adjacent)
                if (other != edge && !other->IsSeam() && !other->IsClosed()) joined = true;
            if (!joined) continue;
            corners.push_back(xyz(vertex->GetPoint()));
            if (ordered_vertices) ordered_vertices->push_back(vertex);
            first[vertex] = nullptr;
        }
    }
    mesh["edge_seam"] = seams;
    mesh["edge_tangent"] = tangents;
    mesh["corner_points"] = corners;
}

enum class SurfaceUse { Display, Partition, Analysis };

py::dict tessellate(SmBrep* brep, const SmTArray<SmFace*>& faces,
                    const SmTessellationParams& parameters, SurfaceUse use)
{
    std::unordered_map<SmFace*, int> face_ids;
    for (ULONG i = 0; i < faces.GetSize(); ++i)
        face_ids[faces[i]] = static_cast<int>(i);

    SmPolyBrep* raw = nullptr;
    const auto status = SmApiTessellate(brep, raw, parameters, FALSE);
    std::unique_ptr<SmPolyBrep> poly(raw);
    check(status, "SmApiTessellate");
    if (!poly)
        throw std::runtime_error("Tessellation returned no mesh");
    SmTArray<SmPolyVertex*> vertices;
    SmTArray<SmPolyFace*> triangles;
    poly->GetPolyVertices(vertices);
    poly->GetPolyFaces(triangles);
    std::unordered_map<SmPolyVertex*, int> vertex_ids;
    std::vector<Point> points, normals;
    std::vector<std::array<int, 3>> indices;
    std::vector<int> source_faces;
    for (ULONG i = 0; i < vertices.GetSize(); ++i)
    {
        vertex_ids[vertices[i]] = static_cast<int>(i);
        points.push_back(xyz(vertices[i]->GetPoint()));
    }
    for (SmPolyFace* triangle : triangles)
    {
        auto* loop = triangle->GetOuterPolyLoop();
        if (!loop)
            throw std::runtime_error("Tessellation produced a face without an outer loop");
        SmTArray<SmPolyEdge*> edges;
        loop->GetPolyEdges(edges);
        if (edges.GetSize() != 3)
            throw std::runtime_error("Tessellation produced a non-triangle");
        const auto original = face_ids.find(triangle->GetOriginalFace());
        if (original == face_ids.end())
            throw std::runtime_error("Triangle has no source BRep face");
        std::array<int, 3> ids;
        for (int i = 0; i < 3; ++i)
            ids[i] = vertex_ids.at(edges[i]->GetStartPolyVertex());
        // SmTess aims outer normals at infinity. For material islands in
        // enclosed cavities the outward side is a bounded void instead.
        const auto up = original->first->GetUpwardFaceuse()->GetRegion();
        const bool reverse = use != SurfaceUse::Partition && !up->IsInfiniteRegion() && up->IsVoid();
        if (reverse) std::swap(ids[1], ids[2]);
        indices.push_back(ids);
        source_faces.push_back(original->second);
        if (use == SurfaceUse::Display)
        {
            auto normal = xyz(triangle->GetNormal(TRUE, FALSE));
            if (reverse) for (auto& coord : normal) coord = -coord;
            normals.push_back(normal);
        }
    }
    py::dict result;
    result["points"] = points;
    result["triangles"] = indices;
    result["triangle_face_ids"] = source_faces;
    if (use == SurfaceUse::Display) result["face_normals"] = normals;
    return result;
}

py::dict mesh(SmBrep* brep, SmTArray<SmEdge*>* ordered_edges = nullptr,
              std::vector<SmVertex*>* ordered_vertices = nullptr, bool triangles_only = false)
{
    SmTArray<SmFace*> faces;
    check(SmApiGetFaces(brep, faces), "SmApiGetFaces");
    SmTessellationParams parameters;
    parameters.dChordHeightTol = .01;
    parameters.dCurveAngleTolDeg = 15;
    parameters.dSurfaceAngleTolDeg = 15;
    auto result = tessellate(brep, faces, parameters,
                             triangles_only ? SurfaceUse::Partition : SurfaceUse::Display);
    if (triangles_only) return result;
    SmTArray<SmPoint3d> edge_points;
    SmTArray<ULONG> counts;
    SmTArray<SmEdge*> local_edges;
    auto& source_edges = ordered_edges ? *ordered_edges : local_edges;
    check(SmApiTessellateBoundaries(brep, 5, edge_points, counts, source_edges), "SmApiTessellateBoundaries");
    py::list boundaries;
    ULONG offset = 0;
    for (ULONG count : counts)
    {
        if (count == 0)
            throw std::runtime_error("CAD edge sampling returned an empty edge");
        std::vector<Point> boundary;
        for (ULONG i = 0; i < count; ++i)
            boundary.push_back(xyz(edge_points[offset++]));
        boundaries.append(py::cast(boundary));
    }
    result["edges"] = boundaries;
    edge_metadata(result, source_edges, ordered_vertices);
    return result; // All arrays are copies; no borrowed native pointers escape.
}

py::dict snapshot(SmBrep* brep)
{
    py::dict result;
    result["metrics"] = measure(brep);
    result["samples"] = point_samples(brep);
    result["section"] = section(brep);
    result["mesh"] = mesh(brep);
    return result;
}

BrepOwner read_brep(const std::filesystem::path& path)
{
    SmBrep* raw = nullptr;
    const auto status = SmApiReadBrepFromFile(path.c_str(), TRUE, TRUE, raw);
    BrepOwner result(raw);
    check(status, "SmApiReadBrepFromFile");
    return result;
}

#include "tags.inc"
#include "modeler.inc"
#include "sheets.inc"
#include "wire.inc"
} // namespace

PYBIND11_MODULE(_watcad_native, m)
{
    SmApiCreateContext();
    m.attr("kernel_commit") = WATCAD_KERNEL_COMMIT;
    m.attr("linear_limits") = true;
    m.attr("_narrow_tags") = watcad::narrow_tags;
    py::class_<sheets::ResolvedCurve>(m, "_ResolvedCurve");
    m.def("wire_boundaries", &sheets::boundaries);
    m.def("wire_piece", &sheets::curve_piece);
    m.def("wire_intersect", &sheets::intersect_shapes);
    m.def("wire_project", &sheets::project_wire);
    m.def("spline3d", &sheets::spline3d, py::arg("spec"));
    m.def("spline_sample", &sheets::spline_sample, py::arg("spec"), py::arg("ratio"));
    m.def("surface_regions", &sheets::surface_regions, py::arg("spec"));
    m.def("surface3d", &sheets::surface3d, py::arg("spec"));
    m.def("surface_sample", &sheets::surface_sample, py::arg("spec"), py::arg("uv") = py::none(),
          py::arg("point") = py::none(), py::arg("face") = 0);
    py::class_<MeasureContext>(m, "MeasureContext")
        .def(py::init<>())
        .def_property_readonly("ready", &MeasureContext::ready)
        .def("sheet_support", &MeasureContext::sheet_support, py::arg("owner"))
        .def("project_mesh", &MeasureContext::project_mesh, py::arg("kind"), py::arg("index"), py::arg("points"))
        .def("analysis_surface", &MeasureContext::analysis_surface, py::arg("owner"), py::arg("size_mm"))
        .def("solve_pairs", &MeasureContext::solve_pairs, py::arg("requests"));
    m.def("evaluate_document", &evaluate_document, py::arg("features"), py::arg("sketches"),
          py::arg("resolve_dressup") = py::none(), py::arg("export_bodies") = py::tuple(),
          py::arg("measure_pairs") = py::tuple(), py::arg("measure_context") = nullptr);
    // The GIL remains held; the process-global API context is used serially.
    m.def("evaluate_case", [](int holes, const std::optional<std::string>& save_path) {
        auto body = create_plate(holes);
        py::dict result = snapshot(body.get());
        if (save_path)
        {
            const auto path = std::filesystem::u8path(*save_path);
            check(SmApiWriteBrepToFile(body.get(), path.c_str(), TRUE), "SmApiWriteBrepToFile");
            body.reset(); // Read independently after destroying the original BRep.
            auto restored = read_brep(path);
            result["restored"] = snapshot(restored.get());
        }
        return result;
    }, py::arg("hole_count"), py::arg("save_path") = std::nullopt);
    m.def("load_brep", [](const std::string& path) {
        auto body = read_brep(std::filesystem::u8path(path));
        return snapshot(body.get());
    });
}
