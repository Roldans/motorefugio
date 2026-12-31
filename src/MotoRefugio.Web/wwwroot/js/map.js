(function () {
  "use strict";

  var pinsElement = document.getElementById("city-pins");
  var mapElement = document.getElementById("map");
  if (!pinsElement || !mapElement || typeof maplibregl === "undefined" || typeof pmtiles === "undefined") {
    return;
  }

  var pins;
  try {
    pins = JSON.parse(pinsElement.textContent);
  } catch (error) {
    return;
  }
  if (!Array.isArray(pins) || pins.length === 0) {
    return;
  }

  var origin = location.origin;
  var protocol = new pmtiles.Protocol();
  maplibregl.addProtocol("pmtiles", protocol.tile);

  mapElement.hidden = false;

  var features = pins.map(function (pin) {
    return {
      type: "Feature",
      geometry: { type: "Point", coordinates: [pin.lon, pin.lat] },
      properties: { name: pin.name, href: pin.href }
    };
  });

  var map = new maplibregl.Map({
    container: mapElement,
    attributionControl: { compact: false, customAttribution: "\u00A9 OpenStreetMap contributors" },
    style: {
      version: 8,
      glyphs: origin + "/static/vendor/glyphs/{fontstack}/{range}.pbf",
      sprite: origin + "/static/vendor/sprite/sprite",
      sources: {
        basemap: {
          type: "vector",
          url: "pmtiles://" + origin + "/static/tiles/placeholder.pmtiles",
          maxzoom: 0
        },
        cities: {
          type: "geojson",
          data: { type: "FeatureCollection", features: features }
        }
      },
      layers: [
        { id: "background", type: "background", paint: { "background-color": "#dbe7ee" } },
        { id: "earth", type: "fill", source: "basemap", "source-layer": "earth", paint: { "fill-color": "#f2efe9" } },
        {
          id: "city-pins",
          type: "circle",
          source: "cities",
          paint: {
            "circle-radius": 7,
            "circle-color": "#b43c1e",
            "circle-stroke-color": "#ffffff",
            "circle-stroke-width": 2
          }
        },
        {
          id: "city-names",
          type: "symbol",
          source: "cities",
          layout: {
            "text-field": ["get", "name"],
            "text-font": ["NotoSans-Regular"],
            "text-size": 12,
            "text-offset": [0, 1.2],
            "text-anchor": "top"
          },
          paint: { "text-color": "#222222", "text-halo-color": "#ffffff", "text-halo-width": 1.5 }
        }
      ]
    }
  });

  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

  var bounds = new maplibregl.LngLatBounds();
  pins.forEach(function (pin) {
    bounds.extend([pin.lon, pin.lat]);
  });
  map.fitBounds(bounds, { padding: 48, maxZoom: 8, duration: 0 });

  map.on("click", "city-pins", function (event) {
    var feature = event.features && event.features[0];
    if (feature && typeof feature.properties.href === "string" && feature.properties.href.charAt(0) === "/") {
      location.assign(feature.properties.href);
    }
  });
  map.on("mouseenter", "city-pins", function () {
    map.getCanvas().style.cursor = "pointer";
  });
  map.on("mouseleave", "city-pins", function () {
    map.getCanvas().style.cursor = "";
  });
})();
