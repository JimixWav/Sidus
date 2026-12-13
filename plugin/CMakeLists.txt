# Sidus plug-in: the sound map of Serum 2 presets, inside a DAW.
# Two editions (plugin/src/Edition.h), chosen with -DSIDUS_EDITION:
#   dev      "Sidus Dev", VST3, reads the project folder: `.venv/bin/python scripts/plugin.py build`
#   release  "Sidus", VST3 and AU, for the .pkg: `.venv/bin/python scripts/package.py build`
# CMake and Ninja live in .venv/.

cmake_minimum_required(VERSION 3.22)
project(SIDUS VERSION 0.1.3 LANGUAGES C CXX OBJCXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_OSX_ARCHITECTURES arm64 CACHE STRING "" FORCE)
set(CMAKE_OSX_DEPLOYMENT_TARGET 12.0 CACHE STRING "" FORCE)

add_subdirectory(../third_party/JUCE JUCE EXCLUDE_FROM_ALL)

set(SIDUS_EDITION dev CACHE STRING "dev or release")
set_property(CACHE SIDUS_EDITION PROPERTY STRINGS dev release)

if(SIDUS_EDITION STREQUAL "release")
    set(SIDUS_PLUGIN_NAME "Sidus")
    set(SIDUS_PLUGIN_CODE Smap)
    set(SIDUS_BUNDLE_ID "community.sidus.plugin")
    set(SIDUS_FORMATS VST3 AU)
    set(SIDUS_WHERE SIDUS_INSTALL_DIR="/Library/Application Support/Sidus")
elseif(SIDUS_EDITION STREQUAL "dev")
    # Same bundle name, so it installs as ~/Library/Audio/Plug-Ins/VST3/Sidus.vst3, the only
    # place the developer allowed (CLAUDE.md); its own name and codes in the hosts.
    set(SIDUS_PLUGIN_NAME "Sidus Dev")
    set(SIDUS_PLUGIN_CODE Sdev)
    set(SIDUS_BUNDLE_ID "community.sidus.dev")
    set(SIDUS_FORMATS VST3)
    get_filename_component(SIDUS_PROJECT "${CMAKE_CURRENT_SOURCE_DIR}/.." REALPATH)
    set(SIDUS_WHERE SIDUS_DEV_HOME="${SIDUS_PROJECT}")
else()
    message(FATAL_ERROR "SIDUS_EDITION must be dev or release, not ${SIDUS_EDITION}")
endif()

set(SIDUS_CORE_SOURCES
    src/Favourites.cpp
    src/Language.cpp
    src/PreviewPlayer.cpp
    src/PresetLibrary.cpp
    src/Refresh.cpp
    src/Setup.cpp)

# The page, built into the plug-in.
juce_add_binary_data(SidusUi SOURCES ui/index.html ui/map.js ui/bridge.js ui/words-en.js ui/words-fr.js)

juce_add_plugin(Sidus
    PRODUCT_NAME "Sidus"
    PLUGIN_NAME "${SIDUS_PLUGIN_NAME}"
    DESCRIPTION "Sound map of Serum 2 presets"
    COMPANY_NAME "Sidus"
    BUNDLE_ID "${SIDUS_BUNDLE_ID}"
    PLUGIN_MANUFACTURER_CODE Sids
    PLUGIN_CODE ${SIDUS_PLUGIN_CODE}
    FORMATS ${SIDUS_FORMATS}
    IS_SYNTH TRUE
    NEEDS_MIDI_INPUT TRUE
    NEEDS_MIDI_OUTPUT FALSE
    EDITOR_WANTS_KEYBOARD_FOCUS TRUE
    VST3_CATEGORIES Instrument Tools
    NEEDS_WEB_BROWSER TRUE
    NEEDS_CURL FALSE
    COPY_PLUGIN_AFTER_BUILD FALSE)  # installed by scripts/plugin.py, never by the build

target_sources(Sidus PRIVATE
    ${SIDUS_CORE_SOURCES}
    src/PluginProcessor.cpp
    src/PluginEditor.cpp
    src/NativeDrag.mm)

target_compile_definitions(Sidus PUBLIC
    ${SIDUS_WHERE}
    JUCE_WEB_BROWSER=1
    JUCE_USE_CURL=0
    JUCE_VST3_CAN_REPLACE_VST2=0
    JUCE_USE_FLAC=1)

target_link_libraries(Sidus
    PRIVATE
        juce::juce_audio_utils
        juce::juce_gui_extra
        SidusUi
        sqlite3
    PUBLIC
        juce::juce_recommended_config_flags
        juce::juce_recommended_warning_flags)

# Unit tests of the parts that do not need a host: `scripts/plugin.py test`.
juce_add_console_app(SidusTests PRODUCT_NAME "SidusTests")
target_sources(SidusTests PRIVATE ${SIDUS_CORE_SOURCES} tests/main.cpp)
target_include_directories(SidusTests PRIVATE src)
target_compile_definitions(SidusTests PRIVATE
    ${SIDUS_WHERE}
    JUCE_WEB_BROWSER=0
    JUCE_USE_CURL=0
    JUCE_USE_FLAC=1
    JUCE_STANDALONE_APPLICATION=1)
target_link_libraries(SidusTests
    PRIVATE
        juce::juce_audio_formats
        juce::juce_audio_basics
        juce::juce_core
        sqlite3
    PUBLIC
        juce::juce_recommended_config_flags
        juce::juce_recommended_warning_flags)
