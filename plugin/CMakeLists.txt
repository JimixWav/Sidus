# Nebula+ plug-in: the sound map inside FL Studio.
# Build with `.venv/bin/python scripts/plugin.py build` (CMake and Ninja live in .venv/).

cmake_minimum_required(VERSION 3.22)
project(NEBULA_PLUS VERSION 0.1.0 LANGUAGES C CXX OBJCXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_OSX_ARCHITECTURES arm64 CACHE STRING "" FORCE)
set(CMAKE_OSX_DEPLOYMENT_TARGET 12.0 CACHE STRING "" FORCE)

add_subdirectory(../third_party/JUCE JUCE EXCLUDE_FROM_ALL)

# The plug-in reads the project's data/ and plugin/ui/ folders at run time: a personal
# build, the path is compiled in (phase 7 will make it a setting).
get_filename_component(NEBULA_HOME "${CMAKE_CURRENT_SOURCE_DIR}/.." REALPATH)

set(NEBULA_CORE_SOURCES
    src/PreviewPlayer.cpp
    src/PresetLibrary.cpp)

juce_add_plugin(NebulaPlus
    PRODUCT_NAME "Nebula+"
    COMPANY_NAME "Nebula+"
    BUNDLE_ID "local.nebulaplus.plugin"
    PLUGIN_MANUFACTURER_CODE Nbpl
    PLUGIN_CODE Nbmp
    FORMATS VST3
    IS_SYNTH TRUE
    NEEDS_MIDI_INPUT TRUE
    NEEDS_MIDI_OUTPUT FALSE
    EDITOR_WANTS_KEYBOARD_FOCUS TRUE
    VST3_CATEGORIES Instrument Tools
    NEEDS_WEB_BROWSER TRUE
    NEEDS_CURL FALSE
    COPY_PLUGIN_AFTER_BUILD FALSE)  # installed by scripts/plugin.py, never by the build

target_sources(NebulaPlus PRIVATE
    ${NEBULA_CORE_SOURCES}
    src/PluginProcessor.cpp
    src/PluginEditor.cpp
    src/NativeDrag.mm)

target_compile_definitions(NebulaPlus PUBLIC
    NEBULA_HOME="${NEBULA_HOME}"
    JUCE_WEB_BROWSER=1
    JUCE_USE_CURL=0
    JUCE_VST3_CAN_REPLACE_VST2=0
    JUCE_USE_FLAC=1)

target_link_libraries(NebulaPlus
    PRIVATE
        juce::juce_audio_utils
        juce::juce_gui_extra
        sqlite3
    PUBLIC
        juce::juce_recommended_config_flags
        juce::juce_recommended_warning_flags)

# Unit tests of the parts that do not need a host: `scripts/plugin.py test`.
juce_add_console_app(NebulaTests PRODUCT_NAME "NebulaTests")
target_sources(NebulaTests PRIVATE ${NEBULA_CORE_SOURCES} tests/main.cpp)
target_include_directories(NebulaTests PRIVATE src)
target_compile_definitions(NebulaTests PRIVATE
    JUCE_WEB_BROWSER=0
    JUCE_USE_CURL=0
    JUCE_USE_FLAC=1
    JUCE_STANDALONE_APPLICATION=1)
target_link_libraries(NebulaTests
    PRIVATE
        juce::juce_audio_formats
        juce::juce_audio_basics
        juce::juce_core
        sqlite3
    PUBLIC
        juce::juce_recommended_config_flags
        juce::juce_recommended_warning_flags)
