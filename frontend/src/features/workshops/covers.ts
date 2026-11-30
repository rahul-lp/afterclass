const workshopCovers: Record<string, string> = {
  "paper-folding": "/workshops/origami.jpg",
  "pour-over": "/workshops/pour-over.jpg",
};

export function workshopCover(id: string) {
  return workshopCovers[id];
}
