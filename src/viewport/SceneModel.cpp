#include "SceneModel.h"

#include <QFile>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQuick3DGeometry>
#include <QQuick3DTextureData>
#include <QUrl>
#include <QVector3D>
#include <algorithm>
#include <utility>

namespace {

// Triangle list with per-vertex position and flat normal (6 floats per vertex),
// followed by a texture coordinate when the mesh has UVs (8 floats per vertex).
class TriangleGeometry : public QQuick3DGeometry
{
public:
    TriangleGeometry() = default;

    void setTriangles(const QVector<float> &positions, const QVector<float> &uvs,
                      const QVector3D &lo, const QVector3D &hi)
    {
        clear(); // called again for each animation frame
        const bool textured = !uvs.isEmpty();
        const int floatsPerVertex = textured ? 8 : 6;
        QByteArray data;
        data.resize(positions.size() / 9 * 3 * floatsPerVertex * int(sizeof(float)));
        float *out = reinterpret_cast<float *>(data.data());
        for (int t = 0; t + 8 < positions.size(); t += 9) {
            const QVector3D a(positions[t], positions[t + 1], positions[t + 2]);
            const QVector3D b(positions[t + 3], positions[t + 4], positions[t + 5]);
            const QVector3D c(positions[t + 6], positions[t + 7], positions[t + 8]);
            QVector3D n = QVector3D::crossProduct(b - a, c - a);
            n = n.lengthSquared() > 0.0f ? n.normalized() : QVector3D(0, 1, 0);
            int uv = t / 9 * 6;
            for (const QVector3D &v : {a, b, c}) {
                *out++ = v.x();
                *out++ = v.y();
                *out++ = v.z();
                *out++ = n.x();
                *out++ = n.y();
                *out++ = n.z();
                if (textured) {
                    *out++ = uvs[uv++];
                    *out++ = uvs[uv++];
                }
            }
        }
        setStride(floatsPerVertex * int(sizeof(float)));
        if (textured)
            addAttribute(QQuick3DGeometry::Attribute::TexCoord0Semantic, 6 * int(sizeof(float)),
                         QQuick3DGeometry::Attribute::F32Type);
        setPrimitiveType(QQuick3DGeometry::PrimitiveType::Triangles);
        addAttribute(QQuick3DGeometry::Attribute::PositionSemantic, 0, QQuick3DGeometry::Attribute::F32Type);
        addAttribute(QQuick3DGeometry::Attribute::NormalSemantic, 3 * int(sizeof(float)),
                     QQuick3DGeometry::Attribute::F32Type);
        setVertexData(data);
        setBounds(lo, hi);
        update();
    }
};

// Decodes one base64 PNG/JPEG from scene.json. Returns nullptr if it is not a readable image.
QQuick3DTextureData *decodeTexture(const QString &base64)
{
    QImage image = QImage::fromData(QByteArray::fromBase64(base64.toLatin1()));
    if (image.isNull())
        return nullptr;
    // UVs have their origin bottom-left and texture data is read from its first row, so flip.
    image = image.convertToFormat(QImage::Format_RGBA8888).flipped(Qt::Vertical);
    auto *texture = new QQuick3DTextureData();
    texture->setSize(image.size());
    texture->setFormat(QQuick3DTextureData::RGBA8);
    texture->setHasTransparency(false);
    texture->setTextureData(QByteArray(reinterpret_cast<const char *>(image.constBits()), image.sizeInBytes()));
    return texture;
}

} // namespace

SceneModel::SceneModel(QObject *parent)
    : QObject(parent)
{
    connect(&m_timer, &QTimer::timeout, this, &SceneModel::advanceFrame);
}

QVariantList SceneModel::meshes() const
{
    return m_meshes;
}

void SceneModel::setPlaying(bool playing)
{
    playing = playing && animated();
    if (playing == m_timer.isActive())
        return;
    if (playing)
        m_timer.start();
    else
        m_timer.stop();
    emit playingChanged();
}

void SceneModel::advanceFrame()
{
    if (m_animations.isEmpty())
        return;
    ++m_frame;
    for (const Animation &a : std::as_const(m_animations))
        static_cast<TriangleGeometry *>(a.geometry)
            ->setTriangles(a.frames.at(m_frame % a.frames.size()), a.uvs, a.lo, a.hi);
}

void SceneModel::releaseMeshes()
{
    setPlaying(false);
    m_animations.clear();
    m_frame = 0;
    // Deleted later, after the view has released them.
    for (const QVariant &old : std::as_const(m_meshes))
        if (QObject *g = old.toMap().value(QStringLiteral("geometry")).value<QObject *>())
            g->deleteLater();
    for (QObject *texture : std::as_const(m_textures))
        texture->deleteLater();
    m_meshes.clear();
    m_textures.clear();
}

void SceneModel::clear()
{
    if (m_meshes.isEmpty())
        return;
    releaseMeshes();
    emit meshesChanged();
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
    struct Mesh {
        QString color; QVector<float> positions; QVector<float> uvs; int texture = -1;
        QVector<QVector<float>> frames; // animation samples, same layout as positions
    };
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
        for (const QJsonValue &f : o.value(QStringLiteral("frames")).toArray()) {
            const QJsonArray values = f.toArray();
            if (values.size() != m.positions.size()) { // a sample that does not fit: show the still mesh
                m.frames.clear();
                break;
            }
            QVector<float> frame;
            frame.reserve(values.size());
            for (const QJsonValue &p : values)
                frame.append(float(p.toDouble()));
            m.frames.append(frame);
        }
        const QJsonArray uvs = o.value(QStringLiteral("uvs")).toArray();
        // UVs are used only if there is exactly one pair per vertex.
        if (!uvs.isEmpty() && uvs.size() == m.positions.size() / 3 * 2) {
            m.uvs.reserve(uvs.size());
            for (const QJsonValue &p : uvs)
                m.uvs.append(float(p.toDouble()));
            m.texture = o.value(QStringLiteral("texture")).toInt(-1);
        }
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

    releaseMeshes();

    // One entry per image in the file; nullptr where the image cannot be decoded.
    QList<QObject *> textures;
    for (const QJsonValue &v : doc.object().value(QStringLiteral("textures")).toArray()) {
        QQuick3DTextureData *texture = decodeTexture(v.toString());
        textures.append(texture);
        if (texture)
            m_textures.append(texture);
    }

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
            for (QVector<float> &frame : m.frames)
                for (int i = 0; i + 2 < frame.size(); i += 3) {
                    const QVector3D p = (QVector3D(frame[i], frame[i + 1], frame[i + 2]) - center) * scale;
                    frame[i] = p.x(); frame[i + 1] = p.y(); frame[i + 2] = p.z();
                    mlo.setX(std::min(mlo.x(), p.x())); mlo.setY(std::min(mlo.y(), p.y())); mlo.setZ(std::min(mlo.z(), p.z()));
                    mhi.setX(std::max(mhi.x(), p.x())); mhi.setY(std::max(mhi.y(), p.y())); mhi.setZ(std::max(mhi.z(), p.z()));
                }
            geometry->setTriangles(m.positions, m.uvs, mlo, mhi);
            if (m.frames.size() > 1)
                m_animations.append({geometry, m.frames, m.uvs, mlo, mhi});
        }
        QVariantMap entry;
        entry.insert(QStringLiteral("geometry"), QVariant::fromValue<QObject *>(geometry));
        entry.insert(QStringLiteral("color"), m.color);
        QObject *texture = m.texture >= 0 && m.texture < textures.size() ? textures.at(m.texture) : nullptr;
        entry.insert(QStringLiteral("texture"), QVariant::fromValue<QObject *>(texture));
        m_meshes.append(entry);
    }
    const double fps = doc.object().value(QStringLiteral("fps")).toDouble(12.0);
    m_timer.setInterval(int(1000.0 / std::clamp(fps, 1.0, 60.0)));
    emit meshesChanged();
    setPlaying(animated());
    return true;
}
