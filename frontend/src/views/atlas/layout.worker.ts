import { layoutTerritories } from "./atlasLayout";
self.onmessage = ({ data }) => self.postMessage(layoutTerritories(data));
