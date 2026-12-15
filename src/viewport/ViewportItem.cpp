#include "ViewportItem.h"

#include <QPainter>

ViewportItem::ViewportItem(QQuickItem *parent)
    : QQuickPaintedItem(parent)
{
    setRenderTarget(QQuickPaintedItem::FramebufferObject);
    setAntialiasing(true);
    setOpaquePainting(true);
}

void ViewportItem::paint(QPainter *painter)
{
    const QRectF r = boundingRect();
    painter->fillRect(r, QColor(0x14, 0x16, 0x1b));

    // Ground grid (placeholder for the real scene view).
    const QPen minor(QColor(0x23, 0x27, 0x2e), 1);
    const QPen major(QColor(0x30, 0x36, 0x40), 1);
    const qreal step = 40.0;
    const QPointF centre = r.center();
    int i = 0;
    for (qreal x = centre.x(); x <= r.right(); x += step, ++i) {
        painter->setPen(i % 5 == 0 ? major : minor);
        painter->drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()));
    }
    for (qreal x = centre.x() - step; x >= r.left(); x -= step, ++i) {
        painter->setPen(i % 5 == 0 ? major : minor);
        painter->drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()));
    }
    for (qreal y = centre.y(); y <= r.bottom(); y += step)
        painter->drawLine(QPointF(r.left(), y), QPointF(r.right(), y));
    for (qreal y = centre.y() - step; y >= r.top(); y -= step)
        painter->drawLine(QPointF(r.left(), y), QPointF(r.right(), y));

    // Axis gizmo: X red, Y green (world Z-up is shown as Y in this 2D placeholder).
    painter->setPen(QPen(QColor(0xd9, 0x4f, 0x4f), 2));
    painter->drawLine(centre, centre + QPointF(60, 0));
    painter->setPen(QPen(QColor(0x5f, 0xc4, 0x6a), 2));
    painter->drawLine(centre, centre + QPointF(0, -60));
}
