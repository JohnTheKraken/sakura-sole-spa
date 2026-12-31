import type { ShopUpgrade } from './types';

export const SHOP_UPGRADES: ShopUpgrade[] = [
  {
    id: 'camellia_elixir',
    name: 'Tsubaki Camellia Oil',
    japaneseName: '椿の雫',
    description: 'Cold-pressed Oshima camellia oil glides twice as effortlessly across the skin.',
    effectText: '+35% oil gliding coverage & luminous shimmer',
    cost: 2200,
    icon: '💧',
  },
  {
    id: 'jade_roller',
    name: 'Kyoto Jade Reflexology Roller',
    japaneseName: '翡翠ローラー',
    description: 'Unlocks the smooth chilled Jade Roller tool for effortless dual-purpose gliding & gentle knot work.',
    effectText: 'Unlocks Jade Roller tool + wider comfort zone',
    cost: 3200,
    icon: '🪷',
  },
  {
    id: 'volcanic_basalt',
    name: 'Mt. Fuji Basalt Stones',
    japaneseName: '富士溶岩石',
    description: 'Hand-polished volcanic stones retain radiant warmth longer during the finale.',
    effectText: '+40% hot stone warmth aura & +15% bliss gain',
    cost: 4000,
    icon: '🪨',
  },
  {
    id: 'master_shiatsu',
    name: 'Ashitsubo Scroll of Mastery',
    japaneseName: '足つぼ秘伝書',
    description: 'Ancient Kyoto reflexology techniques deepen knot melting and expand the pressure sweet-spot.',
    effectText: '+30% knot release speed & +25% pressure tolerance',
    cost: 5200,
    icon: '📜',
  },
  {
    id: 'golden_hinoki',
    name: 'Imperial Hinoki Sanctuary',
    japaneseName: '檜の極み',
    description: 'Upgrades salon ambiance with golden lanterns and premium matcha tea service.',
    effectText: '+35% client tips & instant warm water bonus',
    cost: 6800,
    icon: '🏮',
  },
];
