// A valid pair of control points can have a parameter span below the
// kernel's knot tolerance. Never index a predecessor of the first knot.
#include <SmSmlibAll.h>
#include <SmFilletSolver.h>
#include <nurbs.h>
#include <cstdio>

template<class Generator>
bool rejects_collapsed_span()
{
    SmContext context;
    gw_CPOINT points[2] = {{0, 0, 0, 1}, {1, 0, 0, 1}};
    double params[] = {0, 0, 1.e-14, 1.e-14};
    SmBSplineCurve center(3, 1, 3, 1, points, params, &context);
    SmBSplineCurve first(3, 1, 3, 1, points, params, &context);
    SmBSplineCurve second(3, 1, 3, 1, points, params, &context);
    SmTArray<double> knots;
    if (first.GetKnots(knots) != SM_SUCCESS || knots.GetSize() != 1)
    {
        std::fputs("Expected exactly one unique rail knot.\n", stderr);
        return false;
    }
    Generator generator;
    SmBSplineSurface* result = nullptr;
    return generator.CreateSurfaceFromCurves(context, center, first, second, 1.e-6, FALSE,
        nullptr, nullptr, nullptr, nullptr, result) == SM_ERR && result == nullptr;
}

int main()
{
    if (!rejects_collapsed_span<SmCircularCrossSectionFSG>()) return 1;
    if (!rejects_collapsed_span<SmBlendCurveCrossSectionFSG>()) return 2;
    return 0;
}
