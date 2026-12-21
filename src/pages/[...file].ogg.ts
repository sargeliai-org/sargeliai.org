import { attachmentPaths, serveAttachment } from '../lib/attachments';

export const getStaticPaths = () => attachmentPaths('ogg');
export const GET = serveAttachment;
