#pragma once

#include "PresetLibrary.h"

#include <juce_core/juce_core.h>

namespace sidus
{

/** What the first launch needs to know before it builds the map: where Serum 2 and its
    presets are, whether Serum 1 and Vital are there too, and whether the disk has room. The
    page shows it, the user may pick another preset folder, then sidus.setup does the rest. */
class Setup
{
public:
    struct Places
    {
        juce::Array<juce::File> serum2;          // Serum2.vst3, first found wins
        juce::Array<juce::File> serum2Presets;   // its library
        juce::Array<juce::File> serum1;          // Serum.vst3: optional, plays the .fxp presets
        juce::Array<juce::File> serum1Presets;
        juce::Array<juce::File> vital;           // Vital.vst3: optional, its presets join the same map
        juce::Array<juce::File> vitalPresets;    // Vital's data folder, where its .vital presets are
    };

    /** The usual places on macOS, for the whole machine and for this user. */
    static Places usualPlaces();

    Setup (Paths p, Places places) : paths (std::move (p)), where (std::move (places)) {}

    /** For the page: edition, whether the map exists, what was found, the space. `presets`
        replaces the folder found or saved, when the user chose another one. */
    juce::var describe (const juce::File& presets = {}) const;

    /** The options of sidus.setup for a first launch with this Serum 2 preset folder. */
    juce::StringArray options (const juce::File& presets) const;

    /** The synths found on this Mac, as sidus.setup takes them on every start, refreshes
        included: every synth, with empty paths when it is not there. */
    juce::StringArray synthOptions() const;

    /** Whether a first launch has something to map: Serum 2 with presets in `presets`, or
        Vital with presets. One synth is enough. */
    bool canBuild (const juce::File& presets) const;

    /** The Serum 2 preset folder of config.toml, once a first launch has written it. */
    juce::File savedPresets() const;

    /** Preset files under a folder: .SerumPreset, and .fxp for Serum 1. */
    static int countPresets (const juce::File& folder, bool serum2);

    /** Vital presets (.vital) under a folder. */
    static int countVitalPresets (const juce::File& folder);

    /** The `data_directory` of a Vital.config file, nothing else from it (it also holds the
        user's Vital account). */
    static juce::File vitalDataDirectory (const juce::File& vitalConfig);

    /** Disk space for the Python side, the model and the renders of `presets` presets. */
    static juce::int64 neededBytes (int presets);

private:
    juce::File presetsFolder (const juce::File& chosen) const;
    juce::File vitalPresets() const;  // none without Vital itself

    Paths paths;
    Places where;
};

} // namespace sidus
