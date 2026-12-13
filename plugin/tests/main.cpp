// Unit tests of the plug-in parts that need no host. Run by `scripts/plugin.py test`,
// and by tests/test_plugin.py. Exit code 0 when every test passes.

#include "Favourites.h"
#include "Language.h"
#include "PresetLibrary.h"
#include "PreviewPlayer.h"
#include "Refresh.h"
#include "Setup.h"

#include <juce_audio_formats/juce_audio_formats.h>
#include <signal.h>
#include <spawn.h>
#include <sqlite3.h>
#include <sys/file.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;

using namespace sidus;

namespace
{
std::unique_ptr<Clip> sine (double rate, double seconds, double hz, int presetId)
{
    auto clip = std::make_unique<Clip>();
    clip->sampleRate = rate;
    clip->presetId = presetId;
    clip->audio.setSize (2, (int) (rate * seconds));

    for (int i = 0; i < clip->audio.getNumSamples(); ++i)
    {
        const auto v = 0.5f * (float) std::sin (juce::MathConstants<double>::twoPi * hz * i / rate);
        clip->audio.setSample (0, i, v);
        clip->audio.setSample (1, i, v);
    }

    return clip;
}

/** Renders `seconds` of the player in blocks of 512, as a host would. */
juce::AudioBuffer<float> run (PreviewPlayer& player, double seconds, float gain = 1.0f)
{
    const auto rate = player.getSampleRate();
    juce::AudioBuffer<float> out (2, (int) (rate * seconds));
    out.clear();

    for (int start = 0; start < out.getNumSamples(); start += 512)
    {
        juce::AudioBuffer<float> block (2, juce::jmin (512, out.getNumSamples() - start));
        block.clear();
        player.render (block, 0, block.getNumSamples(), gain);

        for (int ch = 0; ch < 2; ++ch)
            out.copyFrom (ch, start, block, ch, 0, block.getNumSamples());
    }

    return out;
}

int zeroCrossings (const juce::AudioBuffer<float>& audio, int from, int to)
{
    int count = 0;

    for (int i = from + 1; i < to; ++i)
        if ((audio.getSample (0, i - 1) < 0.0f) != (audio.getSample (0, i) < 0.0f))
            ++count;

    return count;
}
} // namespace

class PreviewPlayerTests final : public juce::UnitTest
{
public:
    PreviewPlayerTests() : UnitTest ("PreviewPlayer") {}

    void runTest() override
    {
        beginTest ("plays a clip with a short fade in, then stops at its end");
        {
            PreviewPlayer player;
            player.setSampleRate (48000.0);
            player.play (sine (48000.0, 0.5, 440.0, 7));
            const auto out = run (player, 1.0);
            expectEquals (player.playingPreset(), 0);
            expect (std::abs (out.getSample (0, 0)) < 1e-6f, "starts from silence");
            expect (out.getMagnitude (0, 1000, 10000) > 0.45f, "then plays at full level");
            expect (out.getMagnitude (0, 24100, 23900) < 1e-6f, "silent after the clip");
            player.collectGarbage();
            expectEquals (Clip::alive.load(), 0);
        }

        beginTest ("reports the preset being heard");
        {
            PreviewPlayer player;
            player.setSampleRate (44100.0);
            player.play (sine (44100.0, 1.0, 220.0, 42));
            run (player, 0.1);
            expectEquals (player.playingPreset(), 42);
        }

        beginTest ("stop fades out within 10 ms");
        {
            PreviewPlayer player;
            player.setSampleRate (48000.0);
            player.play (sine (48000.0, 2.0, 440.0, 1));
            run (player, 0.1);
            player.stop();
            const auto out = run (player, 0.1);
            expect (out.getMagnitude (0, 0, 240) > 0.0f, "fades rather than cutting");
            expect (out.getMagnitude (0, 520, out.getNumSamples() - 520) < 1e-6f, "silent after the fade");
            expectEquals (player.playingPreset(), 0);
        }

        beginTest ("a new clip replaces the one playing, and every clip is freed");
        {
            {
                PreviewPlayer player;
                player.setSampleRate (48000.0);

                for (int i = 1; i <= 200; ++i)
                {
                    player.play (sine (48000.0, 1.0, 100.0 + i, i));
                    run (player, 0.02);
                    player.collectGarbage();
                }

                expectEquals (player.playingPreset(), 200);
                expect (Clip::alive.load() <= 3, "no pile-up of old clips");
            }
            expectEquals (Clip::alive.load(), 0);
        }

        beginTest ("stop then play: the new clip plays");
        {
            PreviewPlayer player;
            player.setSampleRate (48000.0);
            player.play (sine (48000.0, 1.0, 440.0, 1));
            run (player, 0.05);
            player.stop();
            player.play (sine (48000.0, 1.0, 440.0, 2));
            run (player, 0.05);
            expectEquals (player.playingPreset(), 2);
        }

        beginTest ("play then stop: silence");
        {
            PreviewPlayer player;
            player.setSampleRate (48000.0);
            player.play (sine (48000.0, 1.0, 440.0, 1));
            player.stop();
            const auto out = run (player, 0.1);
            expect (out.getMagnitude (0, 0, out.getNumSamples()) < 1e-6f);
        }

        beginTest ("a clip made for another sample rate is dropped");
        {
            PreviewPlayer player;
            player.setSampleRate (48000.0);
            player.play (sine (44100.0, 1.0, 440.0, 3));
            const auto out = run (player, 0.1);
            expect (out.getMagnitude (0, 0, out.getNumSamples()) < 1e-6f);
            player.collectGarbage();
            expectEquals (Clip::alive.load(), 0);
        }

        beginTest ("silence() stops at once, for offline rendering");
        {
            PreviewPlayer player;
            player.setSampleRate (48000.0);
            player.play (sine (48000.0, 1.0, 440.0, 1));
            run (player, 0.05);
            player.silence();
            const auto out = run (player, 0.05);
            expect (out.getMagnitude (0, 0, out.getNumSamples()) < 1e-6f);
            expectEquals (player.playingPreset(), 0);
        }

        beginTest ("gain is applied");
        {
            PreviewPlayer player;
            player.setSampleRate (48000.0);
            player.play (sine (48000.0, 1.0, 440.0, 1));
            const auto out = run (player, 0.5, 0.25f);
            expectWithinAbsoluteError (out.getMagnitude (0, 2000, 10000), 0.125f, 0.002f);
        }

        beginTest ("a FLAC file at 44.1 kHz plays at the right pitch and length at 48 kHz");
        {
            auto file = juce::File::createTempFile (".flac");
            {
                const auto source = sine (44100.0, 2.0, 441.0, 0);
                juce::FlacAudioFormat flac;
                std::unique_ptr<juce::OutputStream> stream (file.createOutputStream().release());
                auto writer = flac.createWriterFor (stream, juce::AudioFormatWriterOptions{}
                                                                .withSampleRate (44100.0)
                                                                .withNumChannels (2)
                                                                .withBitsPerSample (24));
                expect (writer != nullptr);

                if (writer != nullptr)
                    writer->writeFromAudioSampleBuffer (source->audio, 0, source->audio.getNumSamples());
            }

            juce::AudioFormatManager formats;
            formats.registerBasicFormats();
            const auto clip = loadClip (file, 48000.0, 9, formats);
            expect (clip != nullptr);

            if (clip != nullptr)
            {
                expectEquals (clip->audio.getNumSamples(), 96000);
                expectEquals (clip->presetId, 9);
                // 441 Hz: 882 crossings per second. One second taken in the middle.
                expectWithinAbsoluteError (zeroCrossings (clip->audio, 48000, 96000 - 1), 882, 2);
                // The timing of the file is kept: no delay from the resampler.
                int first = 0;
                while (first < 1000 && std::abs (clip->audio.getSample (0, first)) < 0.01f) ++first;
                expect (first < 10, "starts at once, found " + juce::String (first));
            }

            file.deleteFile();
        }

        beginTest ("an unreadable file gives no clip");
        {
            auto file = juce::File::createTempFile (".flac");
            file.replaceWithText ("not audio");
            juce::AudioFormatManager formats;
            formats.registerBasicFormats();
            expect (loadClip (file, 48000.0, 1, formats) == nullptr);
            expect (loadClip (juce::File ("/nonexistent/x.flac"), 48000.0, 1, formats) == nullptr);
            file.deleteFile();
        }
    }
};

class PresetLibraryTests final : public juce::UnitTest
{
public:
    PresetLibraryTests() : UnitTest ("PresetLibrary") {}

    void runTest() override
    {
        auto dir = juce::File::createTempFile ("");
        dir.createDirectory();
        const auto file = dir.getChildFile ("sidus.db");

        beginTest ("finds a preset by id, read-only");
        {
            sqlite3* db = nullptr;
            sqlite3_open (file.getFullPathName().toRawUTF8(), &db);
            sqlite3_exec (db, "CREATE TABLE presets (id INTEGER PRIMARY KEY, plugin TEXT, name TEXT, path TEXT);"
                              "INSERT INTO presets VALUES (12, 'serum2', 'Bass é', '/x/Bass é.SerumPreset');",
                          nullptr, nullptr, nullptr);
            sqlite3_close (db);
            const auto before = file.getLastModificationTime();

            PresetLibrary library (file);
            const auto found = library.find (12);
            expect (found.has_value());

            if (found)
            {
                expectEquals (found->plugin, juce::String ("serum2"));
                expectEquals (found->name, juce::String::fromUTF8 ("Bass é"));
                expectEquals (found->path, juce::String::fromUTF8 ("/x/Bass é.SerumPreset"));
            }

            expect (! library.find (13).has_value());
            expect (file.getLastModificationTime() == before, "the database is not written");
        }

        beginTest ("no database: nothing found, and no file created");
        {
            const auto missing = dir.getChildFile ("missing.db");
            expect (! PresetLibrary (missing).find (1).has_value());
            expect (! missing.exists());
        }

        beginTest ("render paths");
        {
            const Paths paths { juce::File ("/p") };
            expectEquals (paths.render ("serum2", 5).getFullPathName(), juce::String ("/p/data/renders/serum2/5.flac"));
            expectEquals (paths.config().getFullPathName(), juce::String ("/p/config.toml"));
        }

        dir.deleteRecursively();
    }
};

class FavouritesTests final : public juce::UnitTest
{
public:
    FavouritesTests() : UnitTest ("Favourites") {}

    void runTest() override
    {
        auto dir = juce::File::createTempFile ("");
        const auto file = dir.getChildFile ("plugin").getChildFile ("favourites.json");

        beginTest ("no file: no favourites");
        expect (Favourites (file).load().empty());

        beginTest ("added and removed, kept sorted, seen by another instance");
        {
            Favourites one (file), two (file);
            expect (one.set (30, true).has_value());
            expect (two.set (4, true).has_value());   // reads what `one` wrote first
            expect (one.set (17, true).has_value());
            expect (two.load() == std::vector<int> { 4, 17, 30 });
            expect (one.set (17, false) == std::optional<std::vector<int>> (std::vector<int> { 4, 30 }));
            expect (one.set (17, false) == std::optional<std::vector<int>> (std::vector<int> { 4, 30 }), "removing twice is harmless");
            expect (Favourites (file).load() == std::vector<int> { 4, 30 });
            expect (dir.getChildFile ("plugin").getNumberOfChildFiles (juce::File::findFiles) == 1, "no temporary file left");
        }

        beginTest ("a damaged file counts as empty and is replaced on the next change");
        {
            file.replaceWithText ("{ not json");
            expect (Favourites (file).load().empty());
            expect (Favourites (file).set (8, true) == std::optional<std::vector<int>> (std::vector<int> { 8 }));
        }

        dir.deleteRecursively();
    }
};

class RefreshTests final : public juce::UnitTest
{
public:
    RefreshTests() : UnitTest ("Refresh") {}

    static bool waitFor (std::function<bool()> condition)
    {
        for (int i = 0; i < 500; ++i, juce::Thread::sleep (20))  // 10 s: a busy Mac (2026-12-12, during pytest) took over 2
            if (condition())
                return true;
        return false;
    }

    void runTest() override
    {
        auto dir = juce::File::createTempFile ("");
        dir.createDirectory();
        // Stands for .venv/bin/python: writes down how it was called, and where.
        const auto python = dir.getChildFile ("python");
        python.replaceWithText ("#!/bin/sh\necho \"$(pwd) $*\" > \"$(dirname \"$0\")/called.txt\"\necho started\n", false, false, "\n");
        python.setExecutePermission (true);
        Refresh::Files files { dir, dir.getChildFile ("refresh.json"), dir.getChildFile ("refresh.lock"), dir.getChildFile ("logs/refresh.log"),
                               { python.getFullPathName(), "-m", "sidus.refresh", "--background" }, {} };
        files.environment.set ("SIDUS_HOME", "/somewhere/else");
        const Refresh refresh (files);

        beginTest ("never ran: not running, empty status");
        expect (! refresh.isRunning());
        expect (refresh.status().getProperty ("running", true) == juce::var (false));
        expect (! refresh.stop());

        beginTest ("started in the background, in the project, with the options");
        {
            expect (refresh.start (Refresh::options (true, true)).isEmpty());
            expect (waitFor ([&] { return dir.getChildFile ("called.txt").existsAsFile(); }));
            expect (dir.getChildFile ("called.txt").loadFileAsString().trim()
                    == dir.getFullPathName() + " -m sidus.refresh --background --reorganise --yes");
            expect (waitFor ([&] { return dir.getChildFile ("logs/refresh.log").loadFileAsString().contains ("started"); }), "output goes to the log");
            dir.getChildFile ("called.txt").deleteFile();
            expect (refresh.start (Refresh::options (false, false)).isEmpty());
            expect (waitFor ([&] { return dir.getChildFile ("called.txt").loadFileAsString().trim().endsWith ("-m sidus.refresh --background"); }));
        }

        beginTest ("the environment of the edition replaces the plug-in's own");
        {
            python.replaceWithText ("#!/bin/sh\necho \"$SIDUS_HOME|$HOME\" > \"$(dirname \"$0\")/called.txt\"\n", false, false, "\n");
            python.setExecutePermission (true);  // a replaced file is a new file
            dir.getChildFile ("called.txt").deleteFile();
            expect (refresh.start ({}).isEmpty());
            expect (waitFor ([&] { return dir.getChildFile ("called.txt").existsAsFile(); }));
            expectEquals (dir.getChildFile ("called.txt").loadFileAsString().trim(),
                          juce::String ("/somewhere/else|") + juce::SystemStats::getEnvironmentVariable ("HOME", {}));
        }

        beginTest ("while a refresh holds the lock: running, no second one, Stop reaches it");
        {
            pid_t sleeper = 0;
            char* sleep[] = { const_cast<char*> ("/bin/sleep"), const_cast<char*> ("30"), nullptr };
            expect (posix_spawn (&sleeper, "/bin/sleep", nullptr, nullptr, sleep, environ) == 0);
            dir.getChildFile ("refresh.json").replaceWithText ("{\"state\": \"running\", \"step\": \"render\", \"pid\": " + juce::String (sleeper) + "}");
            const auto fd = ::open (dir.getChildFile ("refresh.lock").getFullPathName().toRawUTF8(), O_RDWR | O_CREAT, 0644);
            expect (::flock (fd, LOCK_EX | LOCK_NB) == 0);

            expect (refresh.isRunning());
            const auto status = refresh.status();
            expect (status.getProperty ("running", false) == juce::var (true) && status.getProperty ("step", {}) == juce::var ("render"));
            expect (refresh.start ({}).isNotEmpty());
            expect (refresh.stop());
            int ended = 0;
            expect (::waitpid (sleeper, &ended, 0) == sleeper && WIFSIGNALED (ended) && WTERMSIG (ended) == SIGTERM, "the process got SIGTERM");

            ::flock (fd, LOCK_UN);
            ::close (fd);
            expect (! refresh.isRunning());
            expect (! refresh.stop(), "no lock, no signal: the pid in the file may be anybody's now");
        }

        beginTest ("no Python: says so");
        {
            const Refresh lost ({ dir, dir.getChildFile ("r.json"), dir.getChildFile ("r.lock"), dir.getChildFile ("r.log"),
                                  { dir.getChildFile ("nothing").getFullPathName() }, {} });
            expect (lost.start ({}).contains ("no Python"));
        }

        beginTest ("the development edition runs the project's own refresh");
        {
            const auto edition = Refresh::forEdition (dir, dir.getChildFile ("r.json"), dir.getChildFile ("r.lock"), dir.getChildFile ("r.log"));
           #if defined (SIDUS_DEV_HOME)
            expectEquals (edition.command.joinIntoString (" "), dir.getChildFile (".venv/bin/python").getFullPathName() + " -m sidus.refresh --background");
           #else
            expectEquals (edition.command.joinIntoString (" "), juce::String (SIDUS_INSTALL_DIR) + "/runtime/bin/python3 -m sidus.setup --install-dir " SIDUS_INSTALL_DIR " --background");
            expectEquals (edition.environment["PYTHONPATH"], juce::String (SIDUS_INSTALL_DIR) + "/sidus.whl");
           #endif
            expectEquals (edition.environment["SIDUS_HOME"], dir.getFullPathName());
        }

        dir.deleteRecursively();
    }
};

class SetupTests final : public juce::UnitTest
{
public:
    SetupTests() : UnitTest ("Setup") {}

    void runTest() override
    {
        auto dir = juce::File::createTempFile ("");
        const auto presets = dir.getChildFile ("Serum 2 Presets/Presets");
        const auto serum2 = dir.getChildFile ("VST3/Serum2.vst3");
        presets.getChildFile ("Pack A/Bass").createDirectory();
        serum2.createDirectory();
        presets.getChildFile ("Pack A/Bass/one.SerumPreset").create();
        presets.getChildFile ("Pack A/two.fxp").create();
        presets.getChildFile ("Pack A/notes.txt").create();
        presets.getChildFile ("Pack A/._one.SerumPreset").create();  // left by a copy from a FAT disk
        Setup::Places places;
        places.serum2.add (dir.getChildFile ("elsewhere/Serum2.vst3"));
        places.serum2.add (serum2);
        places.serum2Presets.add (presets);
        places.serum1.add (dir.getChildFile ("VST3/Serum.vst3"));  // not installed
        places.serum1Presets.add (dir.getChildFile ("Serum Presets/Presets"));
        const auto vital = dir.getChildFile ("VST3/Vital.vst3");
        const auto vitalData = dir.getChildFile ("Sons/Vital");
        vital.createDirectory();
        vitalData.getChildFile ("Factory/Presets").createDirectory();
        vitalData.getChildFile ("Factory/Presets/Pluck.vital").create();
        vitalData.getChildFile ("Factory/Presets/Pad.vital").create();
        vitalData.getChildFile ("Factory/Wavetables/Saw.vitaltable").create();
        const auto vitalConfig = dir.getChildFile ("Vital.config");
        vitalConfig.replaceWithText ("{\"data_directory\":" + juce::JSON::toString (vitalData.getFullPathName()) + ",\"email\":\"x@y.z\"}");
        places.vital.add (vital);
        places.vitalPresets.add (Setup::vitalDataDirectory (vitalConfig));
        places.vitalPresets.add (dir.getChildFile ("Music/Vital"));  // not there
        const Setup setup (Paths { dir.getChildFile ("home") }, places);

        beginTest ("presets counted, hidden files and other files left out");
        expectEquals (Setup::countPresets (presets, true), 2);
        expectEquals (Setup::countPresets (presets, false), 1);
        expectEquals (Setup::countPresets (dir.getChildFile ("missing"), true), 0);
        expectEquals (Setup::countVitalPresets (vitalData), 2);

        beginTest ("Vital's data folder, from its settings");
        expectEquals (Setup::vitalDataDirectory (vitalConfig).getFullPathName(), vitalData.getFullPathName());
        expect (Setup::vitalDataDirectory (dir.getChildFile ("none.config")) == juce::File());
        dir.getChildFile ("odd.config").replaceWithText ("{\"data_directory\": 3}");
        expect (Setup::vitalDataDirectory (dir.getChildFile ("odd.config")) == juce::File());

        beginTest ("first launch: what was found, no map yet");
        {
            const auto found = setup.describe();
            expect (! (bool) found["ready"]);
            expectEquals (found["serum2"].toString(), serum2.getFullPathName());
            expectEquals (found["presets"].toString(), presets.getFullPathName());
            expectEquals ((int) found["presetCount"], 2);
            expectEquals (found["serum1"].toString(), juce::String());
            expectEquals (found["vital"].toString(), vital.getFullPathName());
            expectEquals (found["vitalPresets"].toString(), vitalData.getFullPathName());
            expectEquals ((int) found["vitalCount"], 2);
            expect ((juce::int64) found["freeBytes"] > 0, "measured on the nearest folder that exists");
            expect ((juce::int64) found["neededBytes"] == Setup::neededBytes (4));
        }

        beginTest ("another folder chosen by the user");
        {
            const auto other = dir.getChildFile ("Mine");
            other.createDirectory();
            other.getChildFile ("a.SerumPreset").create();
            expectEquals (setup.describe (other)["presets"].toString(), other.getFullPathName());
            expectEquals ((int) setup.describe (other)["presetCount"], 1);
        }

        beginTest ("the folder saved by sidus.setup comes back");
        {
            dir.getChildFile ("home").createDirectory();
            dir.getChildFile ("home/config.toml").replaceWithText ("[serum1]\npresets = \"/nope\"\n\n[serum2]\nvst3 = \"/x\"\npresets = \"/Volumes/Sons/Serum \\\"2\\\"\"\n");
            expectEquals (setup.savedPresets().getFullPathName(), juce::String ("/Volumes/Sons/Serum \"2\""));
            expectEquals (setup.describe()["presets"].toString(), juce::String ("/Volumes/Sons/Serum \"2\""));
        }

        beginTest ("the map exists: ready");
        {
            Paths { dir.getChildFile ("home") }.map().create();
            expect ((bool) setup.describe()["ready"]);
        }

        beginTest ("options of the first launch, for this edition");
        {
            const auto options = setup.options (presets);
           #if defined (SIDUS_DEV_HOME)
            expectEquals (options.joinIntoString (" "), juce::String ("--yes"));
           #else
            expectEquals (options.joinIntoString ("|"), "--serum2-vst3|" + serum2.getFullPathName() + "|--serum1-vst3||--serum1-presets|"
                                                         + "|--vital-vst3|" + vital.getFullPathName() + "|--vital-presets|" + vitalData.getFullPathName()
                                                         + "|--presets|" + presets.getFullPathName() + "|--yes");
           #endif
            expect (setup.canBuild (presets));
            expect (setup.canBuild (dir.getChildFile ("missing")), "Vital alone is enough");
        }

        beginTest ("the synths found, on every start");
        expectEquals (setup.synthOptions().joinIntoString ("|"), "--serum2-vst3|" + serum2.getFullPathName() + "|--serum1-vst3||--serum1-presets|"
                                                                  + "|--vital-vst3|" + vital.getFullPathName() + "|--vital-presets|" + vitalData.getFullPathName());

        beginTest ("Serum 2 alone, Vital alone, neither");
        {
            Setup::Places serumOnly = places, vitalOnly = places, neither = places;
            serumOnly.vital.clear();
            vitalOnly.serum2.clear();
            neither.vital.clear();
            neither.serum2.clear();
            const Setup a (Paths { dir.getChildFile ("home") }, serumOnly), b (Paths { dir.getChildFile ("home") }, vitalOnly),
                        c (Paths { dir.getChildFile ("home") }, neither);
            expect (a.canBuild (presets) && ! a.canBuild (dir.getChildFile ("missing")));
            expect (a.synthOptions().joinIntoString ("|").endsWith ("|--vital-vst3||--vital-presets|"));
            expect (b.canBuild (presets) && b.synthOptions()[1].isEmpty());
           #if ! defined (SIDUS_DEV_HOME)
            expect (! b.options (presets).contains ("--presets"), "no Serum 2: no Serum 2 folder");
           #endif
            expect (! c.canBuild (presets));
        }

        beginTest ("no Vital, no Vital presets, even when its folder is there");
        {
            Setup::Places without = places;
            without.vital.clear();
            without.vital.add (dir.getChildFile ("VST3/None.vst3"));
            const Setup other (Paths { dir.getChildFile ("home") }, without);
            expectEquals (other.describe()["vitalPresets"].toString(), juce::String());
            expectEquals ((int) other.describe()["vitalCount"], 0);
            expectEquals (other.synthOptions()[other.synthOptions().indexOf ("--vital-presets") + 1], juce::String());
        }

        dir.deleteRecursively();
    }
};

class LanguageTests final : public juce::UnitTest
{
public:
    LanguageTests() : UnitTest ("Language") {}

    void runTest() override
    {
        const auto dir = juce::File::createTempFile ("sidus-language");
        dir.createDirectory();
        const auto settings = dir.getChildFile ("reg.xml");
        const auto write = [&settings] (const juce::String& language)
        {
            settings.replaceWithText ("<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<XMLReg><Key Name=\"Key1\"><Key Name=\"HKEY_CURRENT_USER\"><Key Name=\"Software\">"
                                      "<Key Name=\"Image-Line\"><Key Name=\"Shared\"><Key Name=\"Paths\"><Value Name=\"Language\" Type=\"2\">no</Value></Key>"
                                      "<Key Name=\"Language\"><Value Name=\"Program language\" Type=\"2\">" + language + "</Value>"
                                      "<Value Name=\"Regional note names\" Type=\"2\">0</Value></Key></Key></Key></Key></Key></Key></XMLReg>\n");
        };

        beginTest ("FL Studio's language, as its settings keep it");
        write ("fr");
        expectEquals (Language::ofFlStudio (settings), juce::String ("fr"));
        expectEquals (Language::ofFlStudio (dir.getChildFile ("missing.xml")), juce::String());
        settings.replaceWithText ("not xml");
        expectEquals (Language::ofFlStudio (settings), juce::String());

        beginTest ("French or English");
        expectEquals (Language::supported ("fr-CH"), juce::String ("fr"));
        expectEquals (Language::supported ("fr_FR"), juce::String ("fr"));
        expectEquals (Language::supported ("it-CH"), juce::String ("en"));
        expectEquals (Language::supported (""), juce::String ("en"));

        beginTest ("FL Studio first, then the Mac");
        write ("de");
        expectEquals (Language::pick (true, settings, "fr-CH"), juce::String ("en"), "FL in German: English, not the Mac's French");
        write ("fr");
        expectEquals (Language::pick (true, settings, "en-US"), juce::String ("fr"));
        expectEquals (Language::pick (false, settings, "en-US"), juce::String ("en"), "another host: the Mac's language");
        expectEquals (Language::pick (true, dir.getChildFile ("missing.xml"), "fr-CH"), juce::String ("fr"));

        if (Language::flSettings().existsAsFile())  // this Mac's FL Studio: its real settings parse (read only)
        {
            beginTest ("the settings of this Mac's FL Studio");
            expectEquals (Language::ofFlStudio (Language::flSettings()).length(), 2);
        }

        dir.deleteRecursively();
    }
};

static LanguageTests languageTests;
static PreviewPlayerTests previewPlayerTests;
static PresetLibraryTests presetLibraryTests;
static FavouritesTests favouritesTests;
static RefreshTests refreshTests;
static SetupTests setupTests;

int main()
{
    juce::UnitTestRunner runner;
    runner.setAssertOnFailure (false);
    runner.runTests ({ &languageTests, &previewPlayerTests, &presetLibraryTests, &favouritesTests, &refreshTests, &setupTests });  // not JUCE's own tests

    int failures = 0;

    for (int i = 0; i < runner.getNumResults(); ++i)
        failures += runner.getResult (i)->failures;

    std::printf ("%s: %d failure(s)\n", failures == 0 ? "PASSED" : "FAILED", failures);
    return failures == 0 ? 0 : 1;
}
