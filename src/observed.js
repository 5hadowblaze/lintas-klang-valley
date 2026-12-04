import { fetchJSON } from './ui.js';

export function observationPlayback(city) {
  let archive,
    latest,
    lastSecond = -1;

  async function openArchive() {
    archive ||= await fetchJSON('/data/observed-20251015.json');
    if (!archive.observations?.length) throw Error(archive.message || 'This dated GPS archive is unavailable in this installation.');
    lastSecond = -1;
  }

  function historical(minute) {
    if (!archive) return;
    const epoch = Math.min(
      archive.endExclusive - 1,
      archive.start + Math.floor((minute - 480) * 60),
    );
    if (epoch === lastSecond) return;
    lastSecond = epoch;
    const fixes = new Map();
    for (const row of archive.observations) {
      if (row.timestamp <= epoch && row.timestamp >= epoch - 120) {
        const prev = fixes.get(row.id);
        if (!prev || row.timestamp > prev.timestamp) fixes.set(row.id, row);
      }
    }
    const snapshots = ['bus', 'feeder'].map((feed) => ({
      feed,
      status: 'archived',
      feedTimestamp: epoch,
      observations: [...fixes.values()].filter((row) => row.feed === feed),
    }));
    city()?.setObservations(snapshots, { replace: true });
  }

  async function current(refresh) {
    let disconnected = false;
    try {
      latest = (
        await fetchJSON(
          '/api/v1/observations/buses' + (refresh ? '?online=true' : ''),
        )
      ).feeds;
    } catch (error) {
      if (!latest) throw error;
      disconnected = true;
    }
    const feeds = disconnected
      ? latest.map((f) => ({ ...f, status: 'outage' }))
      : latest;
    city()?.setObservations(feeds, { replace: true });
    const stamp = Math.max(...feeds.map((f) => f.feedTimestamp || 0));
    const date = new Date(stamp * 1000);
    const dateLabel = new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Asia/Kuala_Lumpur',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date);
    const outage = disconnected || feeds.some((f) => f.status === 'outage');
    const recent = feeds.every((f) => f.status === 'recent');
    return {
      minute: (date.getUTCHours() * 60 + date.getUTCMinutes() + 480) % 1440,
      message:
        (outage
          ? 'Feed interrupted · last available positions'
          : recent
            ? 'Recent bus GPS'
            : 'Archived bus GPS') +
        ' · ' +
        dateLabel +
        ' MYT',
    };
  }

  return { openArchive, historical, current };
}
