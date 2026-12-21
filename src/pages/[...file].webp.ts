import { attachmentPaths, serveAttachment } from '../lib/attachments';

export const getStaticPaths = () => attachmentPaths('webp');
export const GET = serveAttachment;
