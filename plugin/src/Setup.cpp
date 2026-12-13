#include "Setup.h"

#include "Edition.h"

namespace sidus
{

namespace
{
juce::File firstExisting (const juce::Array<juce::File>& candidates, bool folder)
{
    for (const auto& f : candidates)
        if (folder ? f.isDirectory() : f.exists())
            return f;
    return {};
}

juce::String pathOf (const juce::File& f)
{
    return f == juce::File() ? juce::String() : f.getFullPathName();
}

int countFiles (const juce::File& folder, const juce::String& patterns)
{
    if (! folder.isDirectory())
        return 0;

    int count = 0;

    for (const auto& entry : juce::RangedDirectoryIterator (folder, true, patterns, juce::File::findFiles))
        count += entry.isHidden() ? 0 : 1;
    return count;
}
} // namespace

Setup::Places Setup::usualPlaces()
{
    const auto user = juce::File::getSpecialLocation (juce::File::userHomeDirectory);
    const juce::File system ("/");
    Places places;

    for (const auto& base : { system, user })
    {
        const auto plugins = base.getChildFile ("Library/Audio/Plug-Ins/VST3");
        const auto presets = base.getChildFile ("Library/Audio/Presets/Xfer Records");
        places.serum2.add (plugins.getChildFile ("Serum2.vst3"));
        places.serum2Presets.add (presets.getChildFile ("Serum 2 Presets/Presets"));
        places.serum1.add (plugins.getChildFile ("Serum.vst3"));
        places.serum1Presets.add (presets.getChildFile ("Serum Presets/Presets"));
        places.vital.add (plugins.getChildFile ("Vital.vst3"));
    }

    // Vital keeps its presets where its own settings say, ~/Music/Vital unless moved.
    const auto moved = vitalDataDirectory (user.getChildFile ("Library/Application Support/vital/Vital.config"));

    if (moved != juce::File())
        places.vitalPresets.add (moved);
    places.vitalPresets.add (user.getChildFile ("Music/Vital"));
    return places;
}

int Setup::countPresets (const juce::File& folder, bool serum2)
{
    return countFiles (folder, serum2 ? "*.SerumPreset;*.fxp" : "*.fxp");
}

int Setup::countVitalPresets (const juce::File& folder)
{
    return countFiles (folder, "*.vital");
}

juce::File Setup::vitalDataDirectory (const juce::File& vitalConfig)
{
    if (! vitalConfig.existsAsFile())
        return {};

    const auto folder = juce::JSON::parse (vitalConfig.loadFileAsString())["data_directory"];
    return folder.isString() && juce::File::isAbsolutePath (folder.toString()) ? juce::File (folder.toString()) : juce::File();
}

juce::int64 Setup::neededBytes (int presets)
{
    // Measured on the development Mac: 1.5 GB of libraries, a 0.8 GB model, and 0.5 MB
    // of render per preset (1.0 GB for 2,111). Rounded up.
    return (juce::int64) 2'600'000'000 + (juce::int64) presets * 600'000;
}

juce::File Setup::savedPresets() const
{
    // sidus.setup writes `presets = "…"` with JSON quoting, under [serum2].
    juce::String section;

    for (const auto& line : juce::StringArray::fromLines (paths.config().loadFileAsString()))
    {
        const auto trimmed = line.trim();

        if (trimmed.startsWith ("["))
            section = trimmed.fromFirstOccurrenceOf ("[", false, false).upToFirstOccurrenceOf ("]", false, false).trim();
        else if (section == "serum2" && trimmed.upToFirstOccurrenceOf ("=", false, false).trim() == "presets")
        {
            const auto value = juce::JSON::fromString (trimmed.fromFirstOccurrenceOf ("=", false, false).trim());
            return value.isString() && value.toString().isNotEmpty() ? juce::File (value.toString()) : juce::File();
        }
    }

    return {};
}

juce::File Setup::presetsFolder (const juce::File& chosen) const
{
    if (chosen != juce::File())
        return chosen;

    const auto saved = savedPresets();
    return saved != juce::File() ? saved : firstExisting (where.serum2Presets, true);
}

juce::File Setup::vitalPresets() const
{
    return firstExisting (where.vital, false) == juce::File() ? juce::File() : firstExisting (where.vitalPresets, true);
}

juce::var Setup::describe (const juce::File& chosen) const
{
    const auto presets = presetsFolder (chosen);
    const auto serum1 = firstExisting (where.serum1, false);
    const auto serum1Presets = serum1 == juce::File() ? juce::File() : firstExisting (where.serum1Presets, true);
    const auto count = countPresets (presets, true);
    const auto serum1Count = countPresets (serum1Presets, false);
    const auto vitalFolder = vitalPresets();
    const auto vitalCount = countVitalPresets (vitalFolder);
    // The volume of the home, which may not exist yet.
    auto existing = paths.home;

    while (! existing.isDirectory() && existing.getParentDirectory() != existing)
        existing = existing.getParentDirectory();

    auto* result = new juce::DynamicObject();
    result->setProperty ("edition", Edition::installed ? "installed" : "dev");
    result->setProperty ("ready", paths.map().existsAsFile());
    result->setProperty ("home", paths.home.getFullPathName());
    result->setProperty ("serum2", pathOf (firstExisting (where.serum2, false)));
    result->setProperty ("presets", pathOf (presets));
    result->setProperty ("presetsExist", presets.isDirectory());
    result->setProperty ("presetCount", count);
    result->setProperty ("serum1", pathOf (serum1));
    result->setProperty ("serum1Presets", pathOf (serum1Presets));
    result->setProperty ("serum1Count", serum1Count);
    result->setProperty ("vital", pathOf (firstExisting (where.vital, false)));
    result->setProperty ("vitalPresets", pathOf (vitalFolder));
    result->setProperty ("vitalCount", vitalCount);
    result->setProperty ("freeBytes", existing.getBytesFreeOnVolume());
    result->setProperty ("neededBytes", neededBytes (count + serum1Count + vitalCount));
    return juce::var (result);
}

juce::StringArray Setup::synthOptions() const
{
    const auto serum1 = firstExisting (where.serum1, false);
    const auto serum1Presets = serum1 == juce::File() ? juce::File() : firstExisting (where.serum1Presets, true);
    const auto vitalFolder = vitalPresets();
    const auto both = [] (const juce::File& plugin, const juce::File& folder)
    {
        return folder == juce::File() ? juce::String() : pathOf (plugin);
    };
    return { "--serum2-vst3", pathOf (firstExisting (where.serum2, false)),
             "--serum1-vst3", both (serum1, serum1Presets), "--serum1-presets", pathOf (serum1Presets),
             "--vital-vst3", both (firstExisting (where.vital, false), vitalFolder), "--vital-presets", pathOf (vitalFolder) };
}

bool Setup::canBuild (const juce::File& presets) const
{
    const auto serum2 = firstExisting (where.serum2, false) != juce::File() && countPresets (presets, true) > 0;
    return serum2 || countVitalPresets (vitalPresets()) > 0;
}

juce::StringArray Setup::options (const juce::File& presets) const
{
    if (! Edition::installed)
        return { "--yes" };  // the project's own config.toml says where everything is

    auto result = synthOptions();

    // An empty Serum 2 folder would stop the map: Vital alone then.
    if (firstExisting (where.serum2, false) != juce::File() && countPresets (presets, true) > 0)
        result.addArray (juce::StringArray { "--presets", presets.getFullPathName() });

    result.add ("--yes");  // the user asked for the whole map, however long it takes
    return result;
}

} // namespace sidus
