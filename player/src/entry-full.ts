import "maplibre-gl/dist/maplibre-gl.css";
import "./player.css";
import { start } from "./boot";
import { createMapStage } from "./stage-map";

start(createMapStage);
