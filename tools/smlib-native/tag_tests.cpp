// Independent of SMLib and pybind11, including in a Release build.
#include "identifiers.h"
#include <algorithm>
#include <array>
#include <set>

namespace
{
void require(bool ok)
{
    if (!ok) throw std::logic_error("Native tag invariant failed.");
}

template<typename F> void rejects(F fn)
{
    try { fn(); }
    catch (const std::runtime_error&) { return; }
    throw std::logic_error("Invalid native tag accepted.");
}
}

int main()
{
    using watcad::Id;
    std::array<Id, 8> ids{7, (Id{1} << 31) - 1, Id{1} << 31, (Id{1} << 32) - 1,
                          (Id{1} << 32) + 7, (Id{1} << 53) + 7, (Id{1} << 62) + 7,
                          std::numeric_limits<Id>::max()};
    watcad::TagTable first(static_cast<std::int32_t>(ids.size())), second;
    std::set<long> tokens;
    require(first.encode(0) == 0 && first.decode(0, first.generation()) == 0);
    for (Id id : ids) require(tokens.insert(first.encode(id)).second);
    rejects([&] { first.encode(9); });
    rejects([&] { first.encode(-1); });
    rejects([&] { first.decode(-1, first.generation()); });
    rejects([&] { first.decode(9, first.generation()); });
    std::reverse(ids.begin(), ids.end());
    for (Id id : ids)
    {
        auto a = first.encode(id), b = second.encode(id);
        require(a != b);
        require(first.decode(a, first.generation()) == id);
        require(second.decode(b, second.generation()) == id);
        rejects([&] { second.decode(a, first.generation()); });
    }
}
