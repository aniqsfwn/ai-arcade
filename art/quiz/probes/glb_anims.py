import json, struct, sys
with open(sys.argv[1], "rb") as f:
    data = f.read()
length = struct.unpack_from("<I", data, 12)[0]
gltf = json.loads(data[20:20 + length])
names = [a.get("name") for a in gltf.get("animations", [])]
print(len(names), "animations;", len(gltf.get("nodes", [])), "nodes;", len(gltf.get("skins", [])), "skins")
print(", ".join(names))
print("bones sample:", [n.get("name") for n in gltf["nodes"][:70]])
