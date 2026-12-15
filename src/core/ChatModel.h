#pragma once

#include <QAbstractListModel>
#include <QDateTime>
#include <QVector>
#include <QtQml/qqmlregistration.h>

struct ChatMessage
{
    enum Role { User, Assistant, System };
    Role role = User;
    QString text;
    QDateTime timestamp;
};

// List model backing the chat panel.
class ChatModel : public QAbstractListModel
{
    Q_OBJECT
    QML_ELEMENT

public:
    enum Roles { RoleKindRole = Qt::UserRole + 1, RoleTextRole, RoleTimeRole };
    Q_ENUM(Roles)

    explicit ChatModel(QObject *parent = nullptr);

    int rowCount(const QModelIndex &parent = QModelIndex()) const override;
    QVariant data(const QModelIndex &index, int role) const override;
    QHash<int, QByteArray> roleNames() const override;

    Q_INVOKABLE void append(int kind, const QString &text);
    Q_INVOKABLE void clear();

private:
    QVector<ChatMessage> m_messages;
};
