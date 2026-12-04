import {parquetMetadata,parquetSchema,parquetReadObjects} from './hyparquet/src/index.js';
import {decompressBrotli} from './codecs/src/brotli.js';
import {gunzip} from './codecs/src/gzip.js';
import {decompressLz4,decompressLz4Raw} from './codecs/src/lz4.js';
import {decompress} from './fzstd/esm/index.mjs';
export async function readTable(buffer) {
  const metadata=parquetMetadata(buffer);
  const columns=parquetSchema(metadata).children.map(column=>column.element.name);
  const compressors={GZIP:(bytes,size)=>gunzip(bytes,new Uint8Array(size)),BROTLI:decompressBrotli,
    ZSTD:bytes=>decompress(bytes),LZ4:decompressLz4,LZ4_RAW:decompressLz4Raw};
  return {columns,rows:await parquetReadObjects({file:buffer,metadata,compressors})};
}
