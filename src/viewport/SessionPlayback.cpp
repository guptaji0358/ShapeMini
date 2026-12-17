#include "SessionPlayback.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QUrl>

namespace {

// The recorder stores absolute paths, but always copies the file into step-NNN/. Resolving by
// folder keeps playback working after the workspace moves and never follows a path out of it.
QString stepDir(const QString &sessionDir, int step)
{
    return QDir(sessionDir).filePath(QStringLiteral("step-%1").arg(step, 3, 10, QLatin1Char('0')));
}

QString stepScenePath(const QString &sessionDir, int step)
{
    return QDir(stepDir(sessionDir, step)).filePath(QStringLiteral("scene.json"));
}

// URL of the step's recorded render, or empty. Only the file name of the recorded path is used.
QString stepScreenshotUrl(const QString &sessionDir, int step, QString recorded)
{
    recorded.replace(QLatin1Char('\\'), QLatin1Char('/'));
    const QString name = recorded.section(QLatin1Char('/'), -1);
    if (name.isEmpty())
        return {};
    const QFileInfo file(QDir(stepDir(sessionDir, step)).filePath(name));
    return file.isFile() ? QUrl::fromLocalFile(file.absoluteFilePath()).toString() : QString();
}

QVariantList phaseList(const QJsonArray &recorded)
{
    QVariantList phases;
    for (const QJsonValue &value : recorded) {
        const QJsonObject p = value.toObject();
        const QString phase = p.value(QStringLiteral("phase")).toString();
        if (phase.isEmpty())
            continue;
        phases.append(QVariantMap{{QStringLiteral("phase"), phase},
                                  {QStringLiteral("text"), p.value(QStringLiteral("text")).toString()}});
    }
    return phases;
}

} // namespace

SessionPlayback::SessionPlayback(QObject *parent)
    : QObject(parent)
{
}

void SessionPlayback::setScene(SceneModel *scene)
{
    if (m_scene == scene)
        return;
    m_scene = scene;
    emit sceneChanged();
}

void SessionPlayback::setLiveScenePath(const QString &path)
{
    if (m_liveScenePath == path)
        return;
    m_liveScenePath = path;
    emit liveScenePathChanged();
    refresh();
}

QString SessionPlayback::sessionsDir() const
{
    if (m_liveScenePath.isEmpty())
        return {};
    return QFileInfo(m_liveScenePath).dir().filePath(QStringLiteral("sessions"));
}

void SessionPlayback::setSessionId(const QString &id)
{
    if (m_sessionId == id || !m_sessions.contains(id))
        return;
    m_sessionId = id;
    emit sessionIdChanged();
    readSteps();
}

void SessionPlayback::refresh()
{
    QStringList found;
    const QString root = sessionsDir();
    if (!root.isEmpty()) {
        const QDir dir(root);
        const QStringList names = dir.entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name | QDir::Reversed);
        for (const QString &name : names)
            if (QFileInfo::exists(dir.filePath(name + QStringLiteral("/steps.jsonl"))))
                found.append(name);
    }
    // A session that appears above all known ones is the recording of a run that just
    // happened: select it, so the timeline and screenshots show that run.
    const bool newRun = !m_sessions.isEmpty() && !found.isEmpty() && found.first() > m_sessions.first();
    if (found != m_sessions) {
        m_sessions = found;
        emit sessionsChanged();
    }
    if (newRun || !m_sessions.contains(m_sessionId)) {
        const QString next = m_sessions.value(0);
        if (next != m_sessionId) {
            m_sessionId = next;
            emit sessionIdChanged();
        }
    }
    readSteps();
}

void SessionPlayback::readSteps()
{
    QVariantList steps;
    if (!m_sessionId.isEmpty()) {
        const QString sessionDir = QDir(sessionsDir()).filePath(m_sessionId);
        QFile file(QDir(sessionDir).filePath(QStringLiteral("steps.jsonl")));
        if (file.open(QIODevice::ReadOnly)) {
            const QList<QByteArray> lines = file.readAll().split('\n');
            for (const QByteArray &line : lines) {
                // A half-written or damaged line is skipped; the other steps stay usable.
                const QJsonDocument doc = QJsonDocument::fromJson(line);
                if (!doc.isObject())
                    continue;
                const QJsonObject o = doc.object();
                const int number = o.value(QStringLiteral("step")).toInt();
                if (number <= 0)
                    continue;
                const QJsonObject artifacts = o.value(QStringLiteral("artifacts")).toObject();
                const bool recorded = artifacts.contains(QStringLiteral("scene_json"));
                steps.append(QVariantMap{
                    {QStringLiteral("step"), number},
                    {QStringLiteral("request"), o.value(QStringLiteral("request")).toString()},
                    {QStringLiteral("reply"), o.value(QStringLiteral("reply")).toString()},
                    {QStringLiteral("time"), o.value(QStringLiteral("time")).toString()},
                    {QStringLiteral("hasScene"),
                     recorded && QFileInfo(stepScenePath(sessionDir, number)).isFile()},
                    {QStringLiteral("phases"), phaseList(o.value(QStringLiteral("phases")).toArray())},
                    {QStringLiteral("screenshot"),
                     stepScreenshotUrl(sessionDir, number,
                                       artifacts.value(QStringLiteral("render")).toString())},
                });
            }
        }
    }
    if (steps != m_steps) {
        m_steps = steps;
        emit stepsChanged();
    }
}

void SessionPlayback::setError(const QString &message)
{
    if (m_error == message)
        return;
    m_error = message;
    emit errorChanged();
}

bool SessionPlayback::showStep(int step)
{
    if (!m_scene || m_sessionId.isEmpty())
        return false;
    bool hasScene = false;
    for (const QVariant &entry : std::as_const(m_steps)) {
        const QVariantMap map = entry.toMap();
        if (map.value(QStringLiteral("step")).toInt() == step) {
            hasScene = map.value(QStringLiteral("hasScene")).toBool();
            break;
        }
    }
    if (!hasScene) {
        setError(QStringLiteral("Step %1 has no recorded 3D scene.").arg(step));
        return false;
    }
    if (!m_scene->load(stepScenePath(QDir(sessionsDir()).filePath(m_sessionId), step))) {
        setError(QStringLiteral("The recorded scene of step %1 could not be read.").arg(step));
        return false;
    }
    setError({});
    m_activeSession = m_sessionId;
    m_activeStep = step;
    emit activeChanged();
    return true;
}

void SessionPlayback::leavePlayback()
{
    setError({});
    if (m_activeStep == 0)
        return;
    m_activeStep = 0;
    m_activeSession.clear();
    emit activeChanged();
}

void SessionPlayback::showLive()
{
    if (m_scene && (!QFileInfo::exists(m_liveScenePath) || !m_scene->load(m_liveScenePath)))
        m_scene->clear();
    leavePlayback();
}

void SessionPlayback::showLiveScene(const QString &path)
{
    if (m_scene)
        m_scene->load(path);
    leavePlayback();
}
