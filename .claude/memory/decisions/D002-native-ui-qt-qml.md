# D002 — Native UI with C++ and Qt/QML

- Status: accepted (stated in the product specification)
- Decision: The complete application UI is built with Qt + QML on a C++ native core.
- Context: The app needs its own native interface and identity, separate from Blender's UI.
- Alternatives considered: Electron/web UI; Blender-based UI; other native toolkits.
- Reason for selection: Native performance and control, with a declarative QML layer for the UI, per the specification.
- Consequences: Requires a Qt toolchain and a C++ build setup, which is not yet chosen. Viewport integration with Qt must be verified in M2/M6.
