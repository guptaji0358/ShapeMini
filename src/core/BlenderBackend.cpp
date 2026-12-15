#include "BlenderBackend.h"

#include <QDir>
#include <QFileInfo>
#include <QProcess>
#include <QProcessEnvironment>

BlenderBackend::BlenderBackend(QObject *parent)
    : QObject(parent)
{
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

void BlenderBackend::probe()
{
    m_executable = findExecutable();
    m_version.clear();

    if (!m_executable.isEmpty()) {
        QProcess p;
        p.setProgram(m_executable);
        p.setArguments({QStringLiteral("-b"), QStringLiteral("--factory-startup"),
                        QStringLiteral("--python-expr"),
                        QStringLiteral("import bpy; print('AI3D_BLENDER_VERSION=' + bpy.app.version_string)")});
        p.start();
        if (p.waitForFinished(20000)) {
            const QStringList lines = QString::fromUtf8(p.readAllStandardOutput()).split('\n');
            for (const QString &line : lines) {
                const QString t = line.trimmed();
                if (t.startsWith(QStringLiteral("AI3D_BLENDER_VERSION=")))
                    m_version = t.mid(QStringLiteral("AI3D_BLENDER_VERSION=").size());
            }
        } else {
            p.kill();
        }
    }
    emit changed();
}
