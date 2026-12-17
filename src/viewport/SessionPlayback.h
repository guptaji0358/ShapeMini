#pragma once

#include <QObject>
#include <QPointer>
#include <QString>
#include <QStringList>
#include <QVariantList>
#include <QtQml/qqmlregistration.h>

#include "SceneModel.h"

// Read-only playback of the recordings written by python/studio_agent/recorder.py:
// <workspace>/sessions/<id>/steps.jsonl plus step-NNN/scene.json. Switches the shared SceneModel
// between a recorded step and the live scene (<workspace>/scene.json). Never writes or deletes files.
class SessionPlayback : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(SceneModel *scene READ scene WRITE setScene NOTIFY sceneChanged)
    Q_PROPERTY(QString liveScenePath READ liveScenePath WRITE setLiveScenePath NOTIFY liveScenePathChanged)
    Q_PROPERTY(QStringList sessions READ sessions NOTIFY sessionsChanged)
    Q_PROPERTY(QString sessionId READ sessionId WRITE setSessionId NOTIFY sessionIdChanged)
    // One map per recorded step: step (int), request, reply, time (QString), hasScene (bool),
    // phases (list of {phase, text}), screenshot (file URL of the recorded render, or empty).
    Q_PROPERTY(QVariantList steps READ steps NOTIFY stepsChanged)
    Q_PROPERTY(bool active READ active NOTIFY activeChanged)
    Q_PROPERTY(QString activeSession READ activeSession NOTIFY activeChanged)
    Q_PROPERTY(int activeStep READ activeStep NOTIFY activeChanged)
    Q_PROPERTY(QString error READ error NOTIFY errorChanged)

public:
    explicit SessionPlayback(QObject *parent = nullptr);

    SceneModel *scene() const { return m_scene; }
    void setScene(SceneModel *scene);
    QString liveScenePath() const { return m_liveScenePath; }
    void setLiveScenePath(const QString &path);
    QStringList sessions() const { return m_sessions; }
    QString sessionId() const { return m_sessionId; }
    void setSessionId(const QString &id);
    QVariantList steps() const { return m_steps; }
    bool active() const { return m_activeStep > 0; }
    QString activeSession() const { return m_activeSession; }
    int activeStep() const { return m_activeStep; }
    QString error() const { return m_error; }

    // Re-reads the session list (newest first) and the steps of the selected session.
    Q_INVOKABLE void refresh();
    // Loads the recorded scene of a step of the selected session. On failure the view is unchanged.
    Q_INVOKABLE bool showStep(int step);
    // Leaves playback and shows the live scene (an empty view if there is none).
    Q_INVOKABLE void showLive();
    // A new live scene arrived from the agent: leaves playback and loads it.
    Q_INVOKABLE void showLiveScene(const QString &path);

signals:
    void sceneChanged();
    void liveScenePathChanged();
    void sessionsChanged();
    void sessionIdChanged();
    void stepsChanged();
    void activeChanged();
    void errorChanged();

private:
    QString sessionsDir() const;
    void readSteps();
    void setError(const QString &message);
    void leavePlayback();

    QPointer<SceneModel> m_scene;
    QString m_liveScenePath;
    QStringList m_sessions;
    QString m_sessionId;
    QVariantList m_steps;
    QString m_activeSession;
    int m_activeStep = 0;
    QString m_error;
};
