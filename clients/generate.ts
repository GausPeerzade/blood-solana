/**
 * Writes TypeScript clients from IDLs, with Codama:
 *
 *     node generate.ts                     every program in idl/, into src/
 *     node generate.ts IDL.json FOLDER     a program of your own, into FOLDER/PROGRAM
 *
 * Codama reads the IDL as it is. `clientOf` adds what Anchor's format cannot say: that an account has exactly the
 * length of its layout. The clients tell accounts apart by that and by their kind.
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { rootNodeFromAnchor, type AnchorIdl } from "@codama/nodes-from-anchor";
import { renderVisitor } from "@codama/renderers-js";
import {
  accountNode,
  bottomUpTransformerVisitor,
  createFromRoot,
  instructionNode,
  isNode,
  sizeDiscriminatorNode,
  structTypeNode,
  type AccountNode,
  type Codama,
  type InstructionNode,
  type Node,
  type StructFieldTypeNode,
} from "codama";

/** The bytes that a field of a layout takes. A layout has fields of these types only, and no padding. */
function sizeOf(field: StructFieldTypeNode): number {
  const type = field.type;
  if (isNode(type, "publicKeyTypeNode")) return 32;
  if (isNode(type, "numberTypeNode")) return Number(type.format.slice(1)) / 8;
  if (isNode(type, "fixedSizeTypeNode")) return type.size;
  throw new Error(`${field.name}: a ${type.kind} has no fixed size here`);
}

/** Codama's tree for an IDL that tools/idl wrote. */
export function clientOf(idl: AnchorIdl): Codama {
  // Codama puts a field for the discriminator first, also for one of no bytes, which tells nothing.
  const isEmpty = (first: { name: string; type: Node } | undefined) =>
    first?.name === "discriminator" && isNode(first.type, "fixedSizeTypeNode") && first.type.size === 0;

  const account = (node: AccountNode): AccountNode => {
    if (!isNode(node.data, "structTypeNode")) return node;
    let fields = node.data.fields ?? [];
    let discriminators = node.discriminators ?? [];
    if (isEmpty(fields[0])) [fields, discriminators] = [fields.slice(1), []];
    const size = fields.reduce((sum, f) => sum + sizeOf(f), 0);
    return accountNode({ ...node, size, data: structTypeNode(fields), discriminators: [...discriminators, sizeDiscriminatorNode(size)] });
  };

  const instruction = (node: InstructionNode): InstructionNode => {
    const args = node.arguments ?? [];
    return isEmpty(args[0]) ? instructionNode({ ...node, arguments: args.slice(1), discriminators: [] }) : node;
  };

  const codama = createFromRoot(rootNodeFromAnchor(idl));
  codama.update(
    bottomUpTransformerVisitor([
      { select: "[accountNode]", transform: (node) => (isNode(node, "accountNode") ? account(node) : node) },
      { select: "[instructionNode]", transform: (node) => (isNode(node, "instructionNode") ? instruction(node) : node) },
    ]),
  );
  return codama;
}

/** Writes the client of `idl` into a folder of its name in `folder`, replacing that one. Node runs the code as it is. */
export async function generate(idl: AnchorIdl, folder: string): Promise<void> {
  const name = idl.metadata && "name" in idl.metadata ? idl.metadata.name : "";
  if (!/^[a-z][a-z0-9_]*$/.test(name)) throw new Error("the IDL does not name its program");
  await clientOf(idl).accept(
    renderVisitor(join(folder, name), {
      generatedFolder: "",
      syncPackageJson: false,
      importExtension: "ts",
      erasableSyntax: true,
      kitImportStrategy: "rootOnly",
    }),
  );
}

const read = (path: string): AnchorIdl => JSON.parse(readFileSync(path, "utf8"));

if (process.argv[1] === import.meta.filename) {
  const [idl, folder, ...rest] = process.argv.slice(2);
  if (idl && folder && rest.length === 0) {
    await generate(read(idl), folder);
  } else if (!idl) {
    const here = import.meta.dirname;
    for (const file of readdirSync(join(here, "idl")).sort()) {
      await generate(read(join(here, "idl", file)), join(here, "src"));
    }
  } else {
    console.error("usage: node generate.ts [IDL.json FOLDER]");
    process.exit(2);
  }
}
