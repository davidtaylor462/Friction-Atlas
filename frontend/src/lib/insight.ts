export type RelatedPattern = { id: string; title: string; status: string; reasons: string[] };

export type MapCell = {
  service: string;
  stage: string;
  reports: number;
  people: number;
  severity: number;
  patterns: { id: string; title: string; status: string }[];
};

export type FrictionMap = {
  services: string[];
  stages: string[];
  categories: string[];
  cells: MapCell[];
};

export const cellAt = (map: FrictionMap, service: string, stage: string) =>
  map.cells.find((c) => c.service === service && c.stage === stage);

/** Tint strength for a cell. Kept light so the text on it stays readable. */
export const shade = (reports: number, most: number) => (most ? (0.35 * reports) / most : 0);
