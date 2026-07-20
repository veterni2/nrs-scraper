// Dealroadshow slide downloader — paste into the DevTools Console
// while logged in and viewing the EZEE261 roadshow, then press Enter.
// It fetches each slide with your live session and downloads them in order.
// Chrome will ask once to "allow multiple downloads" — click Allow.

(async () => {
  const urls = [
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/b3c26ff9-62c0-462e-9f2a-ce96464670e9.jpeg?t=1784576127",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/bdac6586-c425-45db-ae99-038b3a9f3b6f.jpeg?t=1784576127",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/bd526482-e7ff-4578-8364-16ef189472d0.jpeg?t=1784576127",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/75f90604-2402-4906-a5f3-85bda63e62ea.jpeg?t=1784576127",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/0c9b9f56-1f36-483f-a81e-ee0da1e5d1ca.jpeg?t=1784576127",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/9a45accc-08a0-4566-bb9a-38dc41e08e1f.jpeg?t=1784576128",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/37f632fe-b954-417b-866d-d5f4787ee3da.jpeg?t=1784576128",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/e9c86645-fa9b-48c8-ad1b-f9e552166194.jpeg?t=1784576128",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/e0a2ceb5-0a02-41bd-8e94-8d2b2cdc78b9.jpeg?t=1784576131",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/95b29011-88d9-48fe-a5a9-ff10b85dc833.jpeg?t=1784576133",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/08b37af1-c0a0-47e7-8bd5-cb3d84a994ba.jpeg?t=1784576135",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/2f27634c-bf6c-469b-a109-62dff888772a.jpeg?t=1784576136",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/47890a50-45c8-4c64-be9a-077be5078153.jpeg?t=1784576138",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/628d2d8a-51a3-4242-9a18-476cee7fd237.jpeg?t=1784576140",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/d6132cf7-2f08-4bf5-8d50-a0f46301c2f8.jpeg?t=1784576141",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/0cb366b5-0abf-45fb-85bb-3b50c52ca650.jpeg?t=1784576143",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/3ba50785-b6aa-4279-954b-48d8fb0e1035.jpeg?t=1784576144",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/63c750a8-9c5c-470c-b14f-04493bf7f4e1.jpeg?t=1784576146",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/6f54c058-eb3b-491c-ac9a-a1796571a0a7.jpeg?t=1784576147",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/f778bb86-1158-4058-a97e-31608a15035a.jpeg?t=1784576149",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/c9c6b536-38b7-4a49-8692-08808090183d.jpeg?t=1784576150",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/3ec13050-4228-40e3-874a-f90962396cd1.jpeg?t=1784576151",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/40c07554-3e93-4184-babd-ef6c3648d090.jpeg?t=1784576153",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/34bbd27f-5c73-461d-b98e-8a8cabf3e920.jpeg?t=1784576154",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/53261496-792e-4c67-9d52-1f628ed605b9.jpeg?t=1784576155",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/a3214c14-3448-4301-859c-81d75e632409.jpeg?t=1784576157",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/90197dab-8723-44b7-aa88-812b20380634.jpeg?t=1784576158",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/946aeae4-e178-4dd3-846d-05d57b06cfee.jpeg?t=1784576159",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/087ef959-17b3-4d2d-85da-49015c21e62e.jpeg?t=1784576161",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/958aa016-ae9c-4008-bc4b-e10359d29305.jpeg?t=1784576162",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/214b118d-2896-4fad-8116-5888f56faad4.jpeg?t=1784576164",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/714335f2-2358-4296-b493-d1a8a5d4cc17.jpeg?t=1784576165",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/17459022-fc67-48e3-8abc-06fbbdd74461.jpeg?t=1784576167",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/7eb15a03-24c7-4194-b762-3754baec155a.jpeg?t=1784576169",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/e1d96950-38c4-4ffe-90bd-84958bbda71b.jpeg?t=1784576170",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/f1c3fd44-6e17-4246-9b34-aed936a5899c.jpeg?t=1784576172",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/cc4858f6-fb3d-4603-8993-a7072dc96fa9.jpeg?t=1784576174",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/761650e0-8c05-49fe-a245-702b6374a96d.jpeg?t=1784576175",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/23270529-4b42-48cc-9cc9-c4eca10faf8a.jpeg?t=1784576177",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/1ab26b1f-66a3-4da2-8e10-c761f0cc9018.jpeg?t=1784576178",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/b4a8cb2f-88da-4346-8364-3f14a013b0cf.jpeg?t=1784576180",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/f662ae31-93d3-4c07-af06-2d6d9a438b87.jpeg?t=1784576182",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/1d3e1a04-dcbb-4593-bcac-07c491ffb56f.jpeg?t=1784576183",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/5224ae98-0300-4425-b423-9d0b2c25b7b5.jpeg?t=1784576185",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/5326c8a0-6e2f-4ca8-a25d-8e79407f3aff.jpeg?t=1784576186",
  "https://dealroadshow.finsight.com/proxy/api/files/cad109e0-7862-4e52-b005-25fbb141d81d/63a806f4-ef6a-4c0c-a2e7-714876fb2cdd/slideshow/dealroadshow/0f2c3bc9-036a-469b-9d37-a6281c0b17c7.jpeg?t=1784576188"
  ];
  console.log(`Downloading ${urls.length} slides...`);
  for (let i = 0; i < urls.length; i++) {
    try {
      const resp = await fetch(urls[i], { credentials: "include" });
      if (!resp.ok) { console.warn(`slide ${i+1}: HTTP ${resp.status}`); continue; }
      const blob = await resp.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `slide_${String(i+1).padStart(2,"0")}.jpg`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(a.href);
      console.log(`saved slide ${i+1}/${urls.length}`);
      await new Promise(r => setTimeout(r, 250));
    } catch (e) {
      console.error(`slide ${i+1} failed:`, e);
    }
  }
  console.log("Done. Check your Downloads folder for slide_01.jpg ... slide_46.jpg");
})();
