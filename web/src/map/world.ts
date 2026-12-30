/** The world the map draws (`/map/world`, built by `scripts/build_map.py`): every country's outline in the map's
 * own units, its name, its continent and the box a tap on it zooms to, and each continent's box. Read once a
 * visit, whichever page draws it first. The outlines are made into shapes by who fills them (`painter.ts`), and here
 * one country at a time, as a pointer is over its box. */
import { useEffect, useState } from "react";

import { api } from "../api";
import { nameOf } from "../i18n";
import { paintWorld, startPainter } from "./painting";

/** West, north, east, south, in the map's units: x from the west, y from the north. */
export type Box = [number, number, number, number];
export type Country = {
  id: string;
  name: string;
  continent: string;
  label: [number, number];
  box: Box;
  path: string;
  /** Its outline coarser, for the world's view (`scripts/build_map.py`'s `FAR`). */
  far: string;
};
export type Continent = { id: string; name: string; box: Box };
export type World = {
  width: number;
  height: number;
  continents: Continent[];
  grid: { x: number[]; y: number[] };
  countries: Country[];
};

let reading: Promise<World> | null = null;
let read: World | null = null;

export function readWorld(): Promise<World> {
  startPainter();
  reading ??= api.get<World>("/map/world").then(
    (sent) => {
      // Named in the language the page is read in.
      read = {
        ...sent,
        continents: sent.continents.map((each) => ({ ...each, name: nameOf("continent", each.id, each.name) })),
        countries: sent.countries.map((each) =>
          ({ ...each, name: each.id ? nameOf("country", each.id, each.name) : each.name })),
      };
      paintWorld(read);
      return read;
    },
    (error) => {
      // Asked again by the next page that draws it, not never.
      reading = null;
      throw error;
    },
  );
  return reading;
}

const shapes = new WeakMap<Country, Path2D>();
/** A country's outline, to be hit by a pointer. */
export function shapeOf(country: Country): Path2D {
  const made = shapes.get(country) ?? new Path2D(country.path);
  shapes.set(country, made);
  return made;
}

/** The world, once it is here, asked for once it is `wanted`; one read before, there from the first. */
export function useWorld(wanted = true): World | null {
  const [world, setWorld] = useState(read);
  useEffect(() => {
    if (!wanted) return;
    let live = true;
    readWorld().then((world) => live && setWorld(world), () => undefined);
    return () => {
      live = false;
    };
  }, [wanted]);
  return wanted ? world : null;
}
