#include "Favourites.h"

#include <algorithm>

namespace sidus
{

juce::CriticalSection& Favourites::lock()
{
    static juce::CriticalSection shared;  // one per process: FL loads the plug-in once
    return shared;
}

std::vector<int> Favourites::load() const
{
    const juce::ScopedLock scoped (lock());
    std::vector<int> ids;
    const auto parsed = juce::JSON::parse (file.loadFileAsString());

    if (const auto* list = parsed.getProperty ("favourites", {}).getArray())
        for (const auto& id : *list)
            if (id.isInt() || id.isInt64() || id.isDouble())
                ids.push_back ((int) id);

    std::sort (ids.begin(), ids.end());
    ids.erase (std::unique (ids.begin(), ids.end()), ids.end());
    return ids;
}

std::optional<std::vector<int>> Favourites::set (int presetId, bool favourite)
{
    const juce::ScopedLock scoped (lock());
    auto ids = load();
    const auto found = std::find (ids.begin(), ids.end(), presetId);

    if (favourite && found == ids.end())
        ids.insert (std::upper_bound (ids.begin(), ids.end(), presetId), presetId);
    else if (! favourite && found != ids.end())
        ids.erase (found);
    else
        return ids;

    juce::Array<juce::var> list;

    for (auto id : ids)
        list.add (id);

    auto* root = new juce::DynamicObject();
    root->setProperty ("format", 1);
    root->setProperty ("favourites", list);

    if (! file.getParentDirectory().createDirectory())
        return std::nullopt;

    // Written next to the file, then renamed over it.
    juce::TemporaryFile temporary (file);

    if (! temporary.getFile().replaceWithText (juce::JSON::toString (juce::var (root)))
        || ! temporary.overwriteTargetFileWithTemporary())
        return std::nullopt;

    return ids;
}

} // namespace sidus
