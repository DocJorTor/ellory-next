import path from 'path';

/** @type {import('next').NextConfig} */
const nextConfig = {
  turbopack: {
    // Anchor the file-system root at the monorepo root so Turbopack stops
    // at /home/brendan/Development/ellory-next instead of scanning all of
    // /home/brendan (triggered by a stray package-lock.json there).
    root: path.resolve(import.meta.dirname, '../..'),
  },
};

export default nextConfig;
