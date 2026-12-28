export interface PolicyCitation {
  policy_id: string;
  title: string;
  department: string;
  section: string;
  effective_date: string;
  version: string;
  language: string;
  snippet: string;
  score: number;
}

export interface Incident {
  incident_id: string;
  title: string;
  category: string;
  department: string | null;
  priority: "P1" | "P2" | "P3" | "P4";
  status: string;
  report_count: number;
  ward_id: string | null;
  latitude: number;
  longitude: number;
  priority_reasons: string[];
  cited_policy: PolicyCitation | null;
  created_at: string;
}

export interface SensorReading {
  event_id: string;
  sensor_id: string;
  sensor_type: "traffic" | "water";
  ward_id: string | null;
  latitude: number;
  longitude: number;
  metric_name: string;
  value: number;
  unit: string;
  is_anomaly: boolean;
  anomaly_reason: string | null;
  recorded_at: string;
}

export interface SensitivePlace {
  place_id: string;
  name: string;
  place_type: string;
  ward_id: string | null;
  latitude: number;
  longitude: number;
}

export interface ReviewItem {
  ticket_id: string;
  source?: string;
  original_text: string;
  english_translation: string;
  detected_language: string;
  department: string | null;
  priority: string;
  priority_reasons: string[];
  cited_policy: PolicyCitation | null;
  pending_merge_of?: string | null;
  merge_similarity?: number | null;
}
