// Merges admin/infrastructure/firestore/indexes.json into the product's firestore.indexes.json
// (deduplicated), so one `firebase deploy --only firestore:indexes` covers both.
import { readFileSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const productFile = process.argv[2] ?? join(here, '../../firestore.indexes.json');
const product = JSON.parse(readFileSync(productFile, 'utf8'));
const admin = JSON.parse(readFileSync(join(here, '../infrastructure/firestore/indexes.json'), 'utf8'));
const key = (i) => JSON.stringify([i.collectionGroup, i.queryScope, i.fields]);
const seen = new Set((product.indexes ?? []).map(key));
const added = admin.indexes.filter((i) => !seen.has(key(i)) && seen.add(key(i)));
product.indexes = [...(product.indexes ?? []), ...added];
const fo = new Map((product.fieldOverrides ?? []).map((f) => [`${f.collectionGroup}/${f.fieldPath}`, f]));
for (const f of admin.fieldOverrides ?? []) if (!fo.has(`${f.collectionGroup}/${f.fieldPath}`)) fo.set(`${f.collectionGroup}/${f.fieldPath}`, f);
product.fieldOverrides = [...fo.values()];
writeFileSync(productFile, JSON.stringify(product, null, 2) + '\n');
console.log(`merge-indexes: +${added.length} indexes (total ${product.indexes.length}), ${product.fieldOverrides.length} field overrides`);
