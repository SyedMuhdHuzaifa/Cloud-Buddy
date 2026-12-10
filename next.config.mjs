/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  async rewrites() {
    const backend = process.env.CLOUDBUDDY_API_INTERNAL || 'http://127.0.0.1:8000';
    return [{ source: '/api/:path*', destination: backend + '/api/:path*' }];
  },
  typescript: {
    ignoreBuildErrors: true,
  },
  images: {
    unoptimized: true,
  },
}

export default nextConfig
