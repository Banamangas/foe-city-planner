/** Repeated buildings in a list, distinct from dimensions and effect multipliers. */
export function buildingCount(name: string, count: number) {
  return count > 1 ? `${count}x ${name}` : name;
}
