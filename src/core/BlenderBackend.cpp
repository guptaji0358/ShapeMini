#include "BlenderBackend.h"

#include <QDir>
#include <QFileInfo>
#include <QProcess>
#include <QProcessEnvironment>
#include <QtConcurrent/QtConcurrentRun>

BlenderBackend::BlenderBackend(QObject *parent)
    : QObject(parent)
{
    connect(&m_watcher, &QFutureWatcher<ProbeResult>::finished, this, [this] {
        const ProbeResult result = m_watcher.result();
        m_executable = result.executable;
        m_version = result.version;
        emit changed();
    });
}

QString BlenderBackend::executable() const { return m_executable; }
QString BlenderBackend::version() const { return m_version; }
bool BlenderBackend::available() const { return !m_version.isEmpty(); }

QString BlenderBackend::findExecutable()
{
    const QString fromEnv = QProcessEnvironment::systemEnvironment().value(QStringLiteral("BLENDER_EXE"));
    if (!fromEnv.isEmpty() && QFileInfo::exists(fromEnv))
        return QFileInfo(fromEnv).absoluteFilePath();

    const QDir root(QStringLiteral("C:/Program Files/Blender Foundation"));
    const QStringList installs = root.entryList(QStringList{QStringLiteral("Blender *")},
                                                QDir::Dirs, QDir::Name | QDir::Reversed);
    for (const QString &dir : installs) {
        const QString candidate = root.filePath(dir + QStringLiteral("/blender.exe"));
        if (QFileInfo::exists(candidate))
            return QFileInfo(candidate).absoluteFilePath();
    }
    return {};
}

// Runs on a worker thread. Touches no QObject state.
BlenderBackend::ProbeResult BlenderBackend::runProbe()
{
    ProbeResult result;
    result.executable = findExecutable();
    if (result.executable.isEmpty())
        return result;

    QProcess p;
    p.setProgram(result.executable);
    p.setArguments({QStringLiteral("-b"), QStringLiteral("--factory-startup"),
                    QStringLiteral("--python-expr"),
                    QStringLiteral("import bpy; print('AI3D_BLENDER_VERSION=' + bpy.app.version_string)")});
    p.start();
    if (p.waitForFinished(20000)) {
        const QStringList lines = QString::fromUtf8(p.readAllStandardOutput()).split('\n');
        for (const QString &line : lines) {
            const QString t = line.trimmed();
            if (t.startsWith(QStringLiteral("AI3D_BLENDER_VERSION=")))
                result.version = t.mid(QStringLiteral("AI3D_BLENDER_VERSION=").size());
        }
    } else {
        p.kill();
    }
    return result;
}

void BlenderBackend::probe()
{
    if (m_watcher.isRunning())
        return;
    m_watcher.setFuture(QtConcurrent::run(&BlenderBackend::runProbe));
}
