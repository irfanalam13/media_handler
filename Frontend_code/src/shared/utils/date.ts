export function localDate(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "Unscheduled";
}
