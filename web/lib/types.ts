export type Material = {
  testOnly?: boolean;
  id: string;
  sku: string;
  material: string;
  color: string;
  hex: string;
};
export type Item = {
  id: string;
  name: string;
  format: string;
  bytes: number;
  state: string;
  quantity: number;
  sha256: string;
  options: {
    filaments?: string[];
    preset?: string;
    colorMap?: Record<string, string>;
  };
  analysis: {
    colors?: number;
    triangles?: number;
    boundsMm?: number[];
    sourceColors?: string[];
    sourceRegions?: { id: string; color: string; label: string }[];
    previewFormat?: string | null;
  };
  approval: null | { configHash: string };
  estimate?: {
    state: string;
    totalMilligrams?: number;
    preset?: string;
    filamentUsage?: { filamentId: string; milligrams: number }[];
  };
  error?: string;
};
export type Draft = {
  id: string;
  revision: number;
  created: number;
  expires: number;
  items: Item[];
};
export type Account = {
  id: string;
  name: string;
  email: string;
  method: string;
};
export type Address = {
  id: string;
  data: Record<string, string>;
  revision: number;
};
export type Order = {
  public_id: string;
  status: string;
  created: number;
  confirmation: string;
  snapshot: Record<string, unknown>;
};
export type Capabilities = {
  google: boolean;
  email: boolean;
  pricing: boolean;
  cod: boolean;
  support: { instagram: string; whatsapp: string };
};
