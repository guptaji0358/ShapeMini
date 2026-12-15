#include "SceneModel.h"

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQuick3DGeometry>
#include <QUrl>
#include <QVector3D>
#include <algorithm>
#include <utility>

namespace {

// Triangle list with per-vertex position and flat normal: 6 floats (24 bytes) per vertex.
class TriangleGeometry : public QQuick3DGeometry
{
public:
    TriangleGeometry() = default;

    void setTriangles(const QVector<float> &positions, const QVector3D &lo, const QVector3D &hi)
    {
        QByteArray data;
        data.resize(positions.size() / 9 * 3 * 6 * int(sizeof(float)));
        float *out = reinterpret_cast<float *>(data.data());
        for (int t = 0; t + 8 < positions.size(); t += 9) {
            const QVector3D a(positions[t], positions[t + 1], positions[t + 2]);
            const QVector3D b(positions[t + 3], positions[t + 4], positions[t + 5]);
            const QVector3D c(positions[t + 6], positions[t + 7], positions[t + 8]);
            QVector3D n = QVector3D::crossProduct(b - a, c - a);
            n = n.lengthSquared() > 0.0f ? n.normalized() : QVector3D(0, 1, 0);
            for (const QVector3D &v : {a, b, c}) {
                *out++ = v.x();
                *out++ = v.y();
                *out++ = v.z();
                *out++ = n.x();
                *out++ = n.y();
                *out++ = n.z();
            }
        }
        setStride(6 * int(sizeof(float)));
        setPrimitiveType(QQuick3DGeometry::PrimitiveType::Triangles);
        addAttribute(QQuick3DGeometry::Attribute::PositionSemantic, 0, QQuick3DGeometry::Attribute::F32Type);
        addAttribute(QQuick3DGeometry::Attribute::NormalSemantic, 3 * int(sizeof(float)),
                     QQuick3DGeometry::Attribute::F32Type);
        setVertexData(data);
        setBounds(lo, hi);
    }
};

} // namespace

SceneModel::SceneModel(QObject *parent)
    : QObject(parent)
{
}

QVariantList SceneModel::meshes() const
{
    return m_meshes;
}

bool SceneModel::load(const QString &pathOrUrl)
{
    const QUrl url(pathOrUrl);
    const QString path = url.isLocalFile() ? url.toLocalFile() : pathOrUrl;
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) {
        emit loadFailed(QStringLiteral("Cannot open scene file: ") + path);
        return false;
    }
    QJsonParseError err;
    const QJsonDocument doc = QJsonDocument::fromJson(file.readAll(), &err);
    if (doc.isNull() || !doc.isObject()) {
        emit loadFailed(QStringLiteral("Malformed scene file: ") + err.errorString());
        return false;
    }

    // Gather every mesh's positions first so the whole scene can be centred and scaled together.
    struct Mesh { QString color; QVector<float> positions; };
    QVector<Mesh> parsed;
    for (const QJsonValue &v : doc.object().value(QStringLiteral("meshes")).toArray()) {
        const QJsonObject o = v.toObject();
        Mesh m;
        m.color = o.value(QStringLiteral("color")).toString(QStringLiteral("#cccccc"));
        const QJsonArray arr = o.value(QStringLiteral("positions")).toArray();
        m.positions.reserve(arr.size());
        for (const QJsonValue &p : arr)
            m.positions.append(float(p.toDouble()));
        m.positions.resize(m.positions.size() / 9 * 9); // whole triangles only
        parsed.append(m);
    }

    QVector3D lo(1e30f, 1e30f, 1e30f), hi(-1e30f, -1e30f, -1e30f);
    for (const Mesh &m : parsed)
        for (int i = 0; i + 2 < m.positions.size(); i += 3) {
            const QVector3D p(m.positions[i], m.positions[i + 1], m.positions[i + 2]);
            lo.setX(std::min(lo.x(), p.x())); lo.setY(std::min(lo.y(), p.y())); lo.setZ(std::min(lo.z(), p.z()));
            hi.setX(std::max(hi.x(), p.x())); hi.setY(std::max(hi.y(), p.y())); hi.setZ(std::max(hi.z(), p.z()));
        }
    const QVector3D center = parsed.isEmpty() ? QVector3D() : (lo + hi) * 0.5f;
    float radius = 0.0f;
    for (const Mesh &m : parsed)
        for (int i = 0; i + 2 < m.positions.size(); i += 3)
            radius = std::max(radius, (QVector3D(m.positions[i], m.positions[i + 1], m.positions[i + 2]) - center).length());
    const float scale = radius > 1e-6f ? 100.0f / radius : 1.0f;

    // Replace the previous scene; old geometry is deleted later, after the view has released it.
    for (const QVariant &old : std::as_const(m_meshes))
        if (QObject *g = old.toMap().value(QStringLiteral("geometry")).value<QObject *>())
            g->deleteLater();
    m_meshes.clear();

    for (Mesh &m : parsed) {
        for (int i = 0; i + 2 < m.positions.size(); i += 3) {
            const QVector3D p = (QVector3D(m.positions[i], m.positions[i + 1], m.positions[i + 2]) - center) * scale;
            m.positions[i] = p.x(); m.positions[i + 1] = p.y(); m.positions[i + 2] = p.z();
        }
        QVector3D mlo(1e30f, 1e30f, 1e30f), mhi(-1e30f, -1e30f, -1e30f);
        for (int i = 0; i + 2 < m.positions.size(); i += 3) {
            const QVector3D p(m.positions[i], m.positions[i + 1], m.positions[i + 2]);
            mlo.setX(std::min(mlo.x(), p.x())); mlo.setY(std::min(mlo.y(), p.y())); mlo.setZ(std::min(mlo.z(), p.z()));
            mhi.setX(std::max(mhi.x(), p.x())); mhi.setY(std::max(mhi.y(), p.y())); mhi.setZ(std::max(mhi.z(), p.z()));
        }
        // No Qt parent: QQuick3DObject is not a QObject parent of this QObject; freed via deleteLater on replace.
        auto *geometry = new TriangleGeometry();
        if (m.positions.isEmpty()) {
            geometry->setBounds(QVector3D(), QVector3D());
        } else {
            geometry->setTriangles(m.positions, mlo, mhi);
        }
        QVariantMap entry;
        entry.insert(QStringLiteral("geometry"), QVariant::fromValue<QObject *>(geometry));
        entry.insert(QStringLiteral("color"), m.color);
        m_meshes.append(entry);
    }
    emit meshesChanged();
    return true;
}
