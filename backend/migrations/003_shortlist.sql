-- Optional values for older saved locations. No fixture cleanup or historical rewrites.
ALTER TABLE saved_locations ADD COLUMN IF NOT EXISTS postal_place_id TEXT;
ALTER TABLE saved_locations ADD COLUMN IF NOT EXISTS radius_m INTEGER NOT NULL DEFAULT 1500;
ALTER TABLE saved_locations ADD COLUMN IF NOT EXISTS visit_checks TEXT NOT NULL DEFAULT '[]';
