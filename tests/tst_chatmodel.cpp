#include <QtTest/QtTest>

#include "core/ChatModel.h"

class TstChatModel : public QObject
{
    Q_OBJECT

private slots:
    void appendAddsRowsInOrder()
    {
        ChatModel m;
        QCOMPARE(m.rowCount(), 0);

        m.append(0, QStringLiteral("hello"));
        m.append(1, QStringLiteral("hi there"));

        QCOMPARE(m.rowCount(), 2);
        QCOMPARE(m.data(m.index(0), ChatModel::RoleTextRole).toString(), QStringLiteral("hello"));
        QCOMPARE(m.data(m.index(0), ChatModel::RoleKindRole).toInt(), 0);
        QCOMPARE(m.data(m.index(1), ChatModel::RoleKindRole).toInt(), 1);
    }

    void clearEmptiesModel()
    {
        ChatModel m;
        m.append(2, QStringLiteral("x"));
        m.clear();
        QCOMPARE(m.rowCount(), 0);
    }

    void invalidIndexReturnsEmptyVariant()
    {
        ChatModel m;
        QVERIFY(!m.data(QModelIndex(), ChatModel::RoleTextRole).isValid());
    }

    void roleNamesExposeQmlProperties()
    {
        ChatModel m;
        const auto names = m.roleNames();
        QCOMPARE(names.value(ChatModel::RoleKindRole), QByteArray("kind"));
        QCOMPARE(names.value(ChatModel::RoleTextRole), QByteArray("text"));
        QCOMPARE(names.value(ChatModel::RoleTimeRole), QByteArray("time"));
    }
};

QTEST_APPLESS_MAIN(TstChatModel)
#include "tst_chatmodel.moc"
