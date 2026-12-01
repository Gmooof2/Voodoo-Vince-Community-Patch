#include "NativeWaterMaterials.h"

namespace vince {
namespace water {
namespace {
constexpr uint32_t kTextureResolverVA = 0x4613f0;

uint32_t U32(const unsigned char* bytes) {
    return uint32_t(bytes[0]) | (uint32_t(bytes[1]) << 8) | (uint32_t(bytes[2]) << 16) |
           (uint32_t(bytes[3]) << 24);
}

bool Finite(float value) { return value >= -3.402823466e+38f && value <= 3.402823466e+38f; }

bool Resolve(const NativeMemory& memory, uint32_t resource, NativeResolveTexture callback,
             void* user, uintptr_t& view) {
    view = 0;
    if (!resource)
        return true;
    return callback(user, memory.Address(kTextureResolverVA), resource, &view) && view;
}

// MSVC x86 std::string (24 bytes): inline buffer or heap pointer at +0, size
// +0x10, capacity +0x14 (heap when capacity >= 16). Null-terminates output.
bool ReadString(const NativeMemory& memory, uintptr_t address, char* output, uint32_t room,
                uint32_t& length) {
    uint32_t size = 0, capacity = 0, data = 0;
    if (!memory.Value(address + 0x10, size) || !memory.Value(address + 0x14, capacity) ||
        size >= room || capacity < size)
        return false;
    uintptr_t from = address;
    if (capacity >= 16) {
        if (!memory.Value(address, data) || !data)
            return false;
        from = data;
    }
    if (size && !memory.Read(from, output, size))
        return false;
    output[size] = 0;
    length = size;
    return true;
}

// std::string ordering as the map's comparator 0x40aeb0: bytes unsigned, then length.
int CompareKey(const char* a, uint32_t aLength, const char* b, uint32_t bLength) {
    const uint32_t common = aLength < bLength ? aLength : bLength;
    for (uint32_t i = 0; i < common; ++i)
        if (a[i] != b[i])
            return static_cast<unsigned char>(a[i]) < static_cast<unsigned char>(b[i]) ? -1 : 1;
    return aLength < bLength ? -1 : aLength > bLength ? 1 : 0;
}
} // namespace

uint32_t FindNativeMaterialById(const NativeMemory& memory, uint32_t materialManager, int materialId) {
    if (!memory.read || !materialManager)
        return 0;
    char key[256 + 12 + 256], extension[256]; // prefix, digits, extension
    uint32_t length = 0, extensionLength = 0;
    if (!ReadString(memory, uintptr_t(materialManager) + 8, key, 256, length) ||
        !ReadString(memory, uintptr_t(materialManager) + 0x20, extension, sizeof(extension),
                    extensionLength))
        return 0;
    // "%d" (0x538762): the name has no ':', so 0x4472c0 always prepends the prefix.
    char digits[12];
    unsigned count = 0;
    uint32_t magnitude = materialId < 0 ? 0u - uint32_t(materialId) : uint32_t(materialId);
    do {
        digits[count++] = char('0' + magnitude % 10);
        magnitude /= 10;
    } while (magnitude);
    if (materialId < 0)
        key[length++] = '-';
    while (count)
        key[length++] = digits[--count];
    // 0x40b370: the extension is appended unless the last of "/\\:." is a '.' that
    // is not the final character.
    uint32_t last = length;
    for (uint32_t i = length; i-- > 0;)
        if (key[i] == '/' || key[i] == '\\' || key[i] == ':' || key[i] == '.') {
            last = i;
            break;
        }
    if (extensionLength && !(last < length && key[last] == '.' && last != length - 1))
        for (uint32_t i = 0; i < extensionLength; ++i)
            key[length++] = extension[i];
    // 0x40b030 (CRT tolower, C locale), then '\\' -> '/' (0x4474a0).
    for (uint32_t i = 0; i < length; ++i) {
        if (key[i] >= 'A' && key[i] <= 'Z')
            key[i] = char(key[i] - 'A' + 'a');
        else if (key[i] == '\\')
            key[i] = '/';
    }
    uint32_t head = 0, node = 0;
    if (!memory.Value(uintptr_t(materialManager), head) || !head ||
        !memory.Value(uintptr_t(head) + 4, node))
        return 0;
    char name[512];
    for (unsigned depth = 0; depth < 64 && node && node != head; ++depth) {
        unsigned char isNil = 1;
        uint32_t nameLength = 0;
        if (!memory.Value(uintptr_t(node) + 0xd, isNil) || isNil ||
            !ReadString(memory, uintptr_t(node) + 0x10, name, sizeof(name), nameLength))
            return 0;
        const int order = CompareKey(key, length, name, nameLength);
        if (!order) {
            uint32_t resource = 0;
            return memory.Value(uintptr_t(node) + 0x28, resource) ? resource : 0;
        }
        if (!memory.Value(uintptr_t(node) + (order < 0 ? 0 : 8), node))
            return 0;
    }
    return 0;
}

uint32_t SelectNativeWaterMaterial(const NativeMemory& memory, uint32_t nodeMaterial,
                                   uint32_t materialManager, bool hasMaterialId, int materialId) {
    if (nodeMaterial || !hasMaterialId)
        return nodeMaterial;
    return FindNativeMaterialById(memory, materialManager, materialId);
}

NativeGlobalsStatus ReadNativeWaterGlobals(const NativeMemory& memory, NativeWaterGlobals* output) {
    if (!memory.read || !output)
        return NativeGlobalsStatus::InvalidArgument;
    NativeWaterGlobals globals = {};
    if (!memory.Value(memory.Address(0xb653f4), globals.game))
        return NativeGlobalsStatus::UnreadableMemory;
    if (!globals.game)
        return NativeGlobalsStatus::NotReady;
    if (!memory.Value(uintptr_t(globals.game) + 0x2c, globals.materialManager))
        return NativeGlobalsStatus::UnreadableMemory;
    if (!globals.materialManager)
        return NativeGlobalsStatus::NotReady;
    if (!memory.Value(uintptr_t(globals.materialManager) + 0x4c,
                      globals.defaultEnvironmentResource))
        return NativeGlobalsStatus::UnreadableMemory;
    if (!globals.defaultEnvironmentResource)
        return NativeGlobalsStatus::NotReady;

    unsigned char stringHeader[24] = {};
    const uintptr_t stringAddress = memory.Address(0xb6670c);
    if (!memory.Read(stringAddress, stringHeader, sizeof(stringHeader)))
        return NativeGlobalsStatus::UnreadableMemory;
    const uint32_t length = U32(stringHeader + 0x10);
    const uint32_t capacity = U32(stringHeader + 0x14);
    if (!length)
        return NativeGlobalsStatus::NotReady;
    if (length >= sizeof(globals.area) || length > capacity)
        return NativeGlobalsStatus::InvalidAreaName;
    const uintptr_t characters = capacity < 16 ? stringAddress : U32(stringHeader);
    if (!memory.Read(characters, globals.area, length + 1))
        return NativeGlobalsStatus::UnreadableMemory;
    if (globals.area[length] != '\0')
        return NativeGlobalsStatus::InvalidAreaName;
    for (uint32_t index = 0; index < length; ++index)
        if (globals.area[index] < 0x20 || globals.area[index] > 0x7e)
            return NativeGlobalsStatus::InvalidAreaName;
    globals.areaLength = length;
    globals.lifetimeToken =
        (uint64_t(globals.materialManager) << 32) | globals.defaultEnvironmentResource;
    *output = globals;
    return NativeGlobalsStatus::Ok;
}

NativeMaterialStatus ResolveNativeWaterMaterial(const NativeMemory& memory,
                                                uint32_t materialResource, uint32_t materialManager,
                                                NativeResolveTexture resolveTexture,
                                                void* resolveUser, NativeWaterMaterial* output,
                                                uint32_t defaultEnvironmentOverride) {
    if (!memory.read || !resolveTexture || !output)
        return NativeMaterialStatus::InvalidArgument;
    NativeWaterMaterial material = {};
    material.present = materialResource != 0;
    if (materialResource) {
        uint32_t textures[7] = {};
        float properties[26] = {};
        if (!memory.Read(uintptr_t(materialResource) + 0x24, textures, sizeof(textures)) ||
            !memory.Value(uintptr_t(materialResource) + 0x40, material.detailType) ||
            !memory.Read(uintptr_t(materialResource) + 0x44, properties, sizeof(properties)))
            return NativeMaterialStatus::UnreadableMemory;
        for (float value : properties)
            if (!Finite(value))
                return NativeMaterialStatus::InvalidMaterialValue;
        material.baseResource = textures[0];
        material.detailResource = textures[1];
        material.environmentResource = textures[2];
        material.reflectivity = properties[0];
        material.specularPower = properties[1];
        for (unsigned channel = 0; channel < 4; ++channel) {
            material.diffuseColor[channel] = properties[2 + channel];
            material.ambientColor[channel] = properties[6 + channel];
            material.specularColor[channel] = properties[10 + channel];
            material.emissiveColor[channel] = properties[14 + channel];
            material.reflectiveColor[channel] = properties[18 + channel];
        }
        for (unsigned channel = 0; channel < 2; ++channel) {
            material.uvRate1[channel] = properties[22 + channel];
            material.uvRate2[channel] = properties[24 + channel];
        }
    } else {
        // WaterField::Draw's explicit null-material branch, not guessed class
        // defaults. It uses these specular/emissive values and no overlay data.
        material.reflectivity = 0.5f;
        material.specularPower = 20.0f;
        material.specularColor[0] = material.specularColor[1] = material.specularColor[2] = 0.5f;
        material.specularColor[3] = 1.0f;
    }
    if (!material.environmentResource) {
        material.usedDefaultEnvironment = true;
        material.environmentResource = defaultEnvironmentOverride;
        if (!material.environmentResource &&
            (!materialManager ||
             !memory.Value(uintptr_t(materialManager) + 0x4c, material.environmentResource)))
            return NativeMaterialStatus::UnreadableMemory;
    }
    if (!material.environmentResource)
        return NativeMaterialStatus::MissingEnvironment;
    if (!Resolve(memory, material.baseResource, resolveTexture, resolveUser, material.baseView) ||
        !Resolve(memory, material.detailResource, resolveTexture, resolveUser,
                 material.detailView) ||
        !Resolve(memory, material.environmentResource, resolveTexture, resolveUser,
                 material.environmentView))
        return NativeMaterialStatus::TextureResolutionFailed;
    *output = material;
    return NativeMaterialStatus::Ok;
}

} // namespace water
} // namespace vince
