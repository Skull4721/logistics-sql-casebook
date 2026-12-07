-- Secondary indexes, created after the bulk load.
-- Rule of thumb used here: index every foreign key that is used to join from
-- the parent side, plus the (entity, time) pairs that the queries filter or
-- order by. Each index below names the query or join it serves.

SET search_path = logistics, public;

-- loads: joins from customers/drivers/trucks and lane lookups
CREATE INDEX loads_customer_id_idx ON loads (customer_id);
CREATE INDEX loads_driver_id_idx ON loads (driver_id);
CREATE INDEX loads_truck_id_idx ON loads (truck_id);
CREATE INDEX loads_origin_destination_idx ON loads (origin_facility_id, destination_facility_id);

-- stops: the unique (load_id, stop_sequence) constraint already serves load_id joins
CREATE INDEX stops_facility_id_idx ON stops (facility_id);

-- billing
CREATE INDEX invoices_customer_id_idx ON invoices (customer_id);
CREATE INDEX invoice_lines_invoice_id_idx ON invoice_lines (invoice_id);
CREATE INDEX payments_invoice_id_idx ON payments (invoice_id);

-- rate lookups "rate in effect for customer X on date D" (see performance case study)
CREATE INDEX customer_rate_history_customer_from_idx
ON customer_rate_history (customer_id, valid_from);

-- fuel: per-truck timelines, dedup and anomaly windows (see performance case study)
CREATE INDEX fuel_purchases_truck_time_idx ON fuel_purchases (truck_id, purchased_at);
CREATE INDEX fuel_purchases_driver_id_idx ON fuel_purchases (driver_id);

CREATE INDEX maintenance_events_truck_date_idx ON maintenance_events (truck_id, event_date);

CREATE INDEX driver_pay_driver_period_idx ON driver_pay (driver_id, pay_period_end);
CREATE INDEX driver_pay_load_id_idx ON driver_pay (load_id);

CREATE INDEX drivers_trained_by_idx ON drivers (trained_by_driver_id);
CREATE INDEX facilities_customer_id_idx ON facilities (customer_id);
