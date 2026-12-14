/** Inert command vocabulary. Consumers own availability, callbacks and permissions. */
export const WORKSPACE_ESSENTIAL_COMMAND_IDS = ['new', 'edit', 'save', 'copy', 'comment', 'context', 'discuss'] as const;
export const WORKSPACE_PRESENTATION_COMMAND_IDS = ['insert-image', 'layout', 'build'] as const;
export type WorkspaceCommandId = typeof WORKSPACE_ESSENTIAL_COMMAND_IDS[number] | typeof WORKSPACE_PRESENTATION_COMMAND_IDS[number];

export type WorkspaceCommandDescriptor = Readonly<{
  id: WorkspaceCommandId;
  label: string;
  shortPurpose: string;
  /** Local, inert SVG path data; no URL, markup, callback or renderer is stored. */
  iconPaths: readonly string[];
}>;

export const WORKSPACE_COMMAND_DESCRIPTORS: readonly WorkspaceCommandDescriptor[] = Object.freeze([
  {id:'new', label:'New', shortPurpose:'Create an item in this workspace.', iconPaths:['M12 5v14M5 12h14']},
  {id:'edit', label:'Edit', shortPurpose:'Edit the selected item.', iconPaths:['m14 5 5 5M4 20l5-1L20 8a2 2 0 0 0-5-5L4 14v6Z']},
  {id:'save', label:'Save', shortPurpose:'Save the current changes.', iconPaths:['M5 3h12l4 4v14H3V3h2Z','M7 3v6h10V3M7 21v-8h10v8']},
  {id:'copy', label:'Copy', shortPurpose:'Copy the current source or editor draft as plain text, without line numbers or interface controls.', iconPaths:['M9 8h11v13H9V8Z','M15 8V3H4v13h5']},
  {id:'comment', label:'Comment', shortPurpose:'Prepare a comment on the selection.', iconPaths:['M21 15a3 3 0 0 1-3 3H9l-6 4V5a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3v10Z','M7 7h10M7 12h7']},
  {id:'context', label:'Context', shortPurpose:'Add the selection to the Context Basket.', iconPaths:['M4 8h16l-2 13H6L4 8Z','m8 8 4-6 4 6M9 12v5M15 12v5']},
  {id:'discuss', label:'Discuss', shortPurpose:'Prepare a discussion about the selection.', iconPaths:['M14 3H5a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h2v4l5-4h7a2 2 0 0 0 2-2v-5','M7 8h5M7 12h8m3-11 1.3 3.7L23 6l-3.7 1.3L18 11l-1.3-3.7L13 6l3.7-1.3L18 1Z']},
  {id:'insert-image', label:'Insert image', shortPurpose:'Insert an authorized workspace image.', iconPaths:['M3 3h18v18H3V3Z','m3 17 5-5 4 4 3-3 6 6','M15 8h.01']},
  {id:'layout', label:'Layout', shortPurpose:'Choose the slide layout.', iconPaths:['M3 3h18v18H3V3Z','M3 9h18M10 9v12']},
  {id:'build', label:'Build', shortPurpose:'Build the saved presentation.', iconPaths:['m8 3-5 9 5 9M16 3l5 9-5 9M14 5l-4 14']},
].map(descriptor => Object.freeze({...descriptor, iconPaths:Object.freeze(descriptor.iconPaths)})) as WorkspaceCommandDescriptor[]);
