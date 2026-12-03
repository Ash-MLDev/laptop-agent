CREATE OR REPLACE VIEW laptops_available AS
SELECT
    l.*,
    l.stock_qty - COALESCE((
        SELECT SUM(b.quantity)
        FROM bookings b
        WHERE b.offer_no = l.offer_no
          AND b.status = 'confirmed'
          AND b.expires_at > now()
    ), 0) AS available_qty
FROM laptops l;
