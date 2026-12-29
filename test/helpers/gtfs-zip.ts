import { crc32 } from 'zlib';

/** Arma un zip sin comprimir con esos archivos. */
export function zip(files: Record<string, string>): Buffer {
  const locals: Buffer[] = [];
  const directory: Buffer[] = [];
  let offset = 0;
  for (const [name, text] of Object.entries(files)) {
    const data = Buffer.from(text);
    const file = Buffer.from(name);
    const common = Buffer.alloc(26);
    common.writeUInt16LE(20, 0);
    common.writeUInt32LE(crc32(data), 10);
    common.writeUInt32LE(data.length, 14);
    common.writeUInt32LE(data.length, 18);
    common.writeUInt16LE(file.length, 22);
    locals.push(Buffer.from('PK\x03\x04', 'latin1'), common, file, data);
    const tail = Buffer.alloc(14);
    tail.writeUInt32LE(offset, 10);
    directory.push(Buffer.from('PK\x01\x02\x14\x00', 'latin1'), common, tail, file);
    offset += 30 + file.length + data.length;
  }
  const central = Buffer.concat(directory);
  const end = Buffer.alloc(18);
  const n = Object.keys(files).length;
  end.writeUInt16LE(n, 4);
  end.writeUInt16LE(n, 6);
  end.writeUInt32LE(central.length, 8);
  end.writeUInt32LE(offset, 12);
  return Buffer.concat([...locals, central, Buffer.from('PK\x05\x06', 'latin1'), end]);
}

/** GTFS minimo: una ruta con dos viajes iguales. `prefix` evita repetir ids entre feeds. */
export function gtfs(version: string, prefix = '', extra: Record<string, string> = {}): Record<string, string> {
  const p = prefix;
  return {
    'agency.txt': `agency_id,agency_name,agency_url,agency_timezone\n${p}A,Metro,https://x,America/Bogota\n`,
    'feed_info.txt': `feed_publisher_name,feed_version\nMOBI,${version}\n`,
    // Con BOM y un campo con coma, como los GTFS reales.
    'routes.txt': `\ufeffroute_id,agency_id,route_short_name,route_long_name,route_type,route_color\n${p}R1,${p}A,1,"Parque, Estación",3,00AA00\n`,
    'stops.txt': `stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n${p}P1,Uno,6.24,-75.58,,${p}E\n${p}P2,Dos,6.25,-75.57,,\n${p}E,Estación,6.24,-75.58,1,\n`,
    'shapes.txt': `shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n${p}S1,6.25,-75.57,2\n${p}S1,6.24,-75.58,1\n`,
    'trips.txt': `route_id,service_id,trip_id,shape_id,direction_id\n${p}R1,L,${p}T1,${p}S1,0\n${p}R1,L,${p}T2,${p}S1,0\n`,
    'stop_times.txt': `trip_id,arrival_time,departure_time,stop_id,stop_sequence\n${p}T1,5:00:00,5:00:00,${p}P1,1\n${p}T1,5:09:00,5:09:00,${p}P2,2\n${p}T2,6:00:00,6:00:00,${p}P1,1\n${p}T2,6:09:00,6:09:00,${p}P2,2\n`,
    ...extra,
  };
}
