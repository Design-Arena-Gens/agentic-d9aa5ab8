import nextConfig from 'eslint-config-next';

const config = [
  ...nextConfig,
  {
    ignores: ['dist/**'],
  },
];

export default config;
