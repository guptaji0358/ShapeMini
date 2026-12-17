#include "LiveActivity.h"

#include <QVariantMap>

LiveActivity::LiveActivity(QObject *parent)
    : QObject(parent)
{
}

int LiveActivity::indexOf(const QString &id) const
{
    for (int i = 0; i < m_runs.size(); ++i)
        if (m_runs.at(i).toMap().value(QStringLiteral("id")).toString() == id)
            return i;
    return -1;
}

void LiveActivity::begin(const QString &id, const QString &request)
{
    if (id.isEmpty() || indexOf(id) >= 0)
        return;
    m_runs.append(QVariantMap{{QStringLiteral("id"), id},
                              {QStringLiteral("request"), request},
                              {QStringLiteral("phases"), QVariantList()}});
    emit runsChanged();
}

void LiveActivity::addPhase(const QString &id, const QString &phase, const QString &text)
{
    const int i = indexOf(id);
    if (i < 0 || phase.isEmpty())
        return;
    QVariantMap run = m_runs.at(i).toMap();
    QVariantList phases = run.value(QStringLiteral("phases")).toList();
    phases.append(QVariantMap{{QStringLiteral("phase"), phase}, {QStringLiteral("text"), text}});
    run.insert(QStringLiteral("phases"), phases);
    m_runs[i] = run;
    emit runsChanged();
}

void LiveActivity::finish(const QString &id)
{
    const int i = indexOf(id);
    if (i < 0)
        return;
    m_runs.removeAt(i);
    emit runsChanged();
}

void LiveActivity::clear()
{
    if (m_runs.isEmpty())
        return;
    m_runs.clear();
    emit runsChanged();
}
