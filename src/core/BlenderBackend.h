#pragma once

#include <QObject>
#include <QString>
#include <QtQml/qqmlregistration.h>

// Locates an external Blender installation and reports its version.
// Blender is used as a separate process (decision D001); this class never links it.
// Lookup order: BLENDER_EXE environment variable, then the newest
// "C:/Program Files/Blender Foundation/Blender X.Y/blender.exe".
class BlenderBackend : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(QString executable READ executable NOTIFY changed)
    Q_PROPERTY(QString version READ version NOTIFY changed)
    Q_PROPERTY(bool available READ available NOTIFY changed)

public:
    explicit BlenderBackend(QObject *parent = nullptr);

    QString executable() const;
    QString version() const;
    bool available() const;

    // Probes Blender in background mode. Blocks at most ~20 s; call once at startup.
    Q_INVOKABLE void probe();

signals:
    void changed();

private:
    static QString findExecutable();

    QString m_executable;
    QString m_version;
};
