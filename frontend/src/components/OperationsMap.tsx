import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "leaflet.markercluster/dist/MarkerCluster.css";
import "leaflet.markercluster/dist/MarkerCluster.Default.css";
import "leaflet.markercluster";
import "leaflet.heat";
import { GeoJSON, MapContainer, TileLayer, useMap, useMapEvents } from "react-leaflet";
import type { Incident, SensitivePlace, SensorReading } from "../types";

const PRIORITY_COLORS: Record<string, string> = {
  P1: "#B91C1C",
  P2: "#C2410C",
  P3: "#1D4ED8",
  P4: "#475569",
};

interface MapLayerState {
  incidents: boolean;
  heatmap: boolean;
  wards: boolean;
  sensors: boolean;
  sensitive: boolean;
}

interface Props {
  incidents: Incident[];
  wardsGeoJson: GeoJSON.FeatureCollection | null;
  sensors: SensorReading[];
  sensitivePlaces: SensitivePlace[];
  layers: MapLayerState;
  onSelectIncident: (inc: Incident) => void;
  onSelectWard: (wardId: string) => void;
  onBboxChange: (bbox: string) => void;
}

function BboxWatcher({ onBboxChange }: { onBboxChange: (bbox: string) => void }) {
  useMapEvents({
    moveend: (e) => {
      const b = e.target.getBounds();
      onBboxChange(`${b.getWest()},${b.getSouth()},${b.getEast()},${b.getNorth()}`);
    },
  });
  return null;
}

function ImperativeLayers({
  incidents,
  sensors,
  sensitivePlaces,
  layers,
  onSelectIncident,
}: Omit<Props, "wardsGeoJson" | "onSelectWard" | "onBboxChange">) {
  const map = useMap();
  const clusterRef = useRef<L.LayerGroup | null>(null);
  const heatRef = useRef<L.Layer | null>(null);
  const sensorRef = useRef<L.LayerGroup | null>(null);
  const sensitiveRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (clusterRef.current) map.removeLayer(clusterRef.current);
    if (layers.incidents) {
      const group = (L as unknown as { markerClusterGroup: () => L.LayerGroup }).markerClusterGroup();
      incidents.slice(0, 1000).forEach((inc) => {
        const color = PRIORITY_COLORS[inc.priority] || "#64748b";
        const radius = Math.min(18, 6 + inc.report_count * 2);
        const marker = L.circleMarker([inc.latitude, inc.longitude], {
          radius,
          color,
          fillColor: color,
          fillOpacity: 0.8,
          weight: 2,
        });
        marker.on("click", () => onSelectIncident(inc));
        marker.bindTooltip(`${inc.priority} (${inc.report_count}): ${inc.title.slice(0, 48)}`);
        group.addLayer(marker);
      });
      group.addTo(map);
      clusterRef.current = group;
    }
  }, [incidents, layers.incidents, map, onSelectIncident]);

  useEffect(() => {
    if (heatRef.current) map.removeLayer(heatRef.current);
    if (layers.heatmap && incidents.length > 0) {
      const pts = incidents.map((i) => [
        i.latitude,
        i.longitude,
        i.priority === "P1" ? 1.0 : 0.5,
      ]);
      const heat = (L as unknown as { heatLayer: (p: unknown, o: unknown) => L.Layer }).heatLayer(
        pts,
        { radius: 22, blur: 16 }
      );
      heat.addTo(map);
      heatRef.current = heat;
    }
  }, [incidents, layers.heatmap, map]);

  useEffect(() => {
    if (sensorRef.current) map.removeLayer(sensorRef.current);
    if (layers.sensors) {
      const grp = L.layerGroup();
      sensors.forEach((s) => {
        const marker = L.circleMarker([s.latitude, s.longitude], {
          radius: 5,
          color: s.is_anomaly ? "#f43f5e" : "#38bdf8",
          fillColor: s.is_anomaly ? "#f43f5e" : "#38bdf8",
          fillOpacity: 0.9,
        });
        marker.bindTooltip(
          `${s.sensor_id}: ${s.value} ${s.unit}${s.is_anomaly ? " [ANOMALY]" : ""}`
        );
        grp.addLayer(marker);
      });
      grp.addTo(map);
      sensorRef.current = grp;
    }
  }, [sensors, layers.sensors, map]);

  useEffect(() => {
    if (sensitiveRef.current) map.removeLayer(sensitiveRef.current);
    if (layers.sensitive) {
      const grp = L.layerGroup();
      sensitivePlaces.forEach((p) => {
        const marker = L.circleMarker([p.latitude, p.longitude], {
          radius: 4,
          color: "#a855f7",
          fillColor: "#a855f7",
          fillOpacity: 0.9,
        });
        marker.bindTooltip(`${p.place_type.toUpperCase()}: ${p.name}`);
        grp.addLayer(marker);
      });
      grp.addTo(map);
      sensitiveRef.current = grp;
    }
  }, [sensitivePlaces, layers.sensitive, map]);

  return null;
}

export function OperationsMap(props: Props) {
  const [tileError, setTileError] = useState(false);
  const tileUrl =
    import.meta.env.VITE_MAP_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";

  const wardCounts: Record<string, number> = {};
  props.incidents.forEach((i) => {
    if (i.ward_id) wardCounts[i.ward_id] = (wardCounts[i.ward_id] || 0) + 1;
  });

  return (
    <div className="relative h-full w-full rounded-2xl overflow-hidden border border-light-outline-variant bg-light-surface">
      <MapContainer center={[17.704, 83.300]} zoom={12} className="h-full w-full">
        {!tileError && (
          <TileLayer
            url={tileUrl}
            attribution="&copy; OpenStreetMap contributors"
            eventHandlers={{ tileerror: () => setTileError(true) }}
          />
        )}
        {props.layers.wards && props.wardsGeoJson && (
          <GeoJSON
            data={props.wardsGeoJson}
            style={(feature) => {
              const wid = feature?.properties?.ward_id as string;
              const cnt = wardCounts[wid] || 0;
              return {
                color: "#64748B",
                weight: 1.25,
                fillColor: cnt > 5 ? "#B91C1C" : cnt > 2 ? "#C2410C" : "#0284C7",
                fillOpacity: 0.12 + Math.min(0.32, cnt * 0.04),
              };
            }}
            onEachFeature={(feature, layer) => {
              const wid = feature.properties?.ward_id;
              const name = feature.properties?.name;
              layer.bindTooltip(`${wid}: ${name} (${wardCounts[wid] || 0} open)`);
              layer.on("click", () => props.onSelectWard(wid));
            }}
          />
        )}
        <BboxWatcher onBboxChange={props.onBboxChange} />
        <ImperativeLayers
          incidents={props.incidents}
          sensors={props.sensors}
          sensitivePlaces={props.sensitivePlaces}
          layers={props.layers}
          onSelectIncident={props.onSelectIncident}
        />
      </MapContainer>
      {tileError && (
        <div className="absolute bottom-2 left-2 z-[1000] rounded-lg bg-light-surface border border-light-outline-variant shadow-floating px-2.5 py-1 text-xs text-light-on-surface-variant">
          Offline fallback canvas (OSM tiles unreachable)
        </div>
      )}
    </div>
  );
}
