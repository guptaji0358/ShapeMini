#pragma once

#include <QObject>
#include <QString>
#include <QVariantList>
#include <QtQml/qqmlregistration.h>

// Chat requests the agent is working on right now, with the phases it has reported so far.
// Held in memory only: once a reply arrives, the recorded step (SessionPlayback) takes over.
class LiveActivity : public QObject
{
    Q_OBJECT
    QML_ELEMENT
    // One map per unanswered request, oldest first: id, request (QString), phases (list of {phase, text}).
    Q_PROPERTY(QVariantList runs READ runs NOTIFY runsChanged)

public:
    explicit LiveActivity(QObject *parent = nullptr);

    QVariantList runs() const { return m_runs; }

    // A request was sent. An empty id (the send failed) is ignored.
    Q_INVOKABLE void begin(const QString &id, const QString &request);
    Q_INVOKABLE void addPhase(const QString &id, const QString &phase, const QString &text);
    Q_INVOKABLE void finish(const QString &id);
    Q_INVOKABLE void clear();

signals:
    void runsChanged();

private:
    int indexOf(const QString &id) const;

    QVariantList m_runs;
};
