import http from "k6/http";
import { sleep } from "k6";

const shop = __ENV.SHOP_URL;
const pages = ["/", "/products", "/products", "/orders"];

export const options = {
  scenarios: {
    visitors: {
      executor: "constant-arrival-rate",
      rate: Number(__ENV.REQUESTS_PER_SECOND),
      timeUnit: "1s",
      duration: "12h",
      preAllocatedVUs: 20,
      maxVUs: 200,
    },
  },
  setupTimeout: "10m",
  discardResponseBodies: true,
  // A Service picks a pod per connection, so every request needs its own one.
  noConnectionReuse: true,
};

export function setup() {
  // On a new cluster the database needs a moment longer than the app.
  while (http.post(`${shop}/products/samples`).status !== 200) {
    sleep(2);
  }
}

export default function () {
  const page = pages[Math.floor(Math.random() * pages.length)];
  http.get(shop + page, { timeout: "5s" });
}
