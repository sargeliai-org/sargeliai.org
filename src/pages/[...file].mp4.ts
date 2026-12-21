import { attachmentPaths, serveAttachment } from '../lib/attachments';

export const getStaticPaths = () => attachmentPaths('mp4');
export const GET = serveAttachment;
