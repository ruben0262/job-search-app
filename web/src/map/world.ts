/** The world the map draws (`/map/world`, built by `scripts/build_map.py`): every country's outline in the map's
 * own units, its name, its continent and the box a tap on it zooms to, and each continent's box. Read once a
 * visit, whichever page draws it first, and the outlines made into shapes the canvas fills and hits. */
import { useEffect, useState } from "react";

import { api } from "../api";
import { nameOf } from "../i18n";

/** West, north, east, south, in the map's units: x from the west, y from the north. */
export type Box = [number, number, number, number];
export type Country = {
  id: string;
  name: string;
  continent: string;
  label: [number, number];
  box: Box;
  shape: Path2D;
  /** Its outline coarser, for the world's view (`scripts/build_map.py`'s `FAR`). */
  far: Path2D;
};
export type Continent = { id: string; name: string; box: Box };
export type World = {
  width: number;
  height: number;
  continents: Continent[];
  grid: { x: number[]; y: number[] };
  countries: Country[];
  /** Every country's outline in one: one stroke draws them all. */
  outline: Path2D;
};

type Sent = Omit<World, "countries" | "outline"> & {
  countries: (Omit<Country, "shape" | "far"> & { path: string; far: string })[];
};

let reading: Promise<World> | null = null;

export function readWorld(): Promise<World> {
  reading ??= api.get<Sent>("/map/world").then(
    (sent) => {
      const outline = new Path2D();
      // Named in the language the page is read in.
      const countries = sent.countries.map(({ path, far, ...rest }) => {
        const shape = new Path2D(path);
        outline.addPath(shape);
        return { ...rest, name: rest.id ? nameOf("country", rest.id, rest.name) : rest.name, shape,
                 far: new Path2D(far) };
      });
      const continents = sent.continents.map((each) => ({ ...each, name: nameOf("continent", each.id, each.name) }));
      return { ...sent, continents, countries, outline };
    },
    (error) => {
      // Asked again by the next page that draws it, not never.
      reading = null;
      throw error;
    },
  );
  return reading;
}

/** The world, once it is here, asked for once it is `wanted`. */
export function useWorld(wanted = true): World | null {
  const [world, setWorld] = useState<World | null>(null);
  useEffect(() => {
    if (!wanted) return;
    let live = true;
    readWorld().then((read) => live && setWorld(read), () => undefined);
    return () => {
      live = false;
    };
  }, [wanted]);
  return world;
}
