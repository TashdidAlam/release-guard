import http from "k6/http";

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
  discardResponseBodies: true,
  // A Service picks a pod per connection, so every request needs its own one.
  noConnectionReuse: true,
};

export function setup() {
  http.post(`${shop}/products/samples`);
}

export default function () {
  http.get(shop + pages[Math.floor(Math.random() * pages.length)]);
}
