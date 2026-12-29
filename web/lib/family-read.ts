/** Bound read-only views, never time out or replay writes. */
export async function readWithin<T>(request: Promise<T>, ms = 8000): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      request,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error("read timeout")), ms);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

export function homeRead<T>(request: Promise<T>) {
  return readWithin(request, 5000).catch(() => null);
}
