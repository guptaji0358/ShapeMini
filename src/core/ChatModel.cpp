#include "ChatModel.h"

ChatModel::ChatModel(QObject *parent)
    : QAbstractListModel(parent)
{
}

int ChatModel::rowCount(const QModelIndex &parent) const
{
    return parent.isValid() ? 0 : m_messages.size();
}

QVariant ChatModel::data(const QModelIndex &index, int role) const
{
    if (!index.isValid() || index.row() < 0 || index.row() >= m_messages.size())
        return {};
    const ChatMessage &m = m_messages.at(index.row());
    switch (role) {
    case RoleKindRole: return static_cast<int>(m.role);
    case RoleTextRole: return m.text;
    case RoleTimeRole: return m.timestamp.toString(QStringLiteral("HH:mm"));
    default: return {};
    }
}

QHash<int, QByteArray> ChatModel::roleNames() const
{
    return {{RoleKindRole, "kind"}, {RoleTextRole, "text"}, {RoleTimeRole, "time"}};
}

void ChatModel::append(int kind, const QString &text)
{
    const int row = m_messages.size();
    beginInsertRows(QModelIndex(), row, row);
    m_messages.append({static_cast<ChatMessage::Role>(kind), text, QDateTime::currentDateTime()});
    endInsertRows();
}

void ChatModel::clear()
{
    beginResetModel();
    m_messages.clear();
    endResetModel();
}
