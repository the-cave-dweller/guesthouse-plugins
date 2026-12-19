/* SPDX-License-Identifier: GPL-2.0-or-later */
typedef unsigned long long U;
typedef unsigned int I;
typedef unsigned char B;
#define MB (1048576ULL)
#ifdef _WIN32
#define API __declspec(dllimport)
typedef void *H;
API H GetStdHandle(I);
API I WriteFile(H,void*,I,I*,void*);
API H VirtualAlloc(H,U,I,I);
API I VirtualFree(H,U,I);
API I GlobalMemoryStatusEx(void*);
API I QueryPerformanceCounter(U*);
API I QueryPerformanceFrequency(U*);
API void Sleep(I);
API void ExitProcess(I);
static void print(char *s,I n){I k; WriteFile(GetStdHandle(-11),s,n,&k,0);}
static U timer(void){U f,t;QueryPerformanceCounter(&t);QueryPerformanceFrequency(&f);return (t/f)*1000000+(t%f)*1000000/f;}
static U visible,available;
static void mem(void){U s[8]={64};GlobalMemoryStatusEx(s);visible=s[1]/MB;available=s[2]/MB;}
static void *take(U size){return VirtualAlloc(0,size,0x3000,4);}
static void give(void *p,U size){(void)size;VirtualFree(p,0,0x8000);}
#else
#ifdef __APPLE__
extern int usleep(unsigned);
extern long write(int,const void*,unsigned long);
extern int clock_gettime(int,void*);
extern void *malloc(unsigned long);
extern void free(void*);
extern int sysctlbyname(const char*,void*,unsigned long*,void*,unsigned long);
extern int host_statistics64(unsigned,int,int*,unsigned*);
extern unsigned mach_host_self(void);
static U visible,available;
static void mem(void){
 unsigned long n=8;U total=0;sysctlbyname("hw.memsize",&total,&n,0,0);visible=total/MB;
 int st[64]={0};unsigned cnt=38;if(!host_statistics64(mach_host_self(),4,st,&cnt))available=(U)(st[0]+st[2])*4096/MB;
}
#define CT 6
#else
#include <unistd.h>
#include <stdlib.h>
#include <time.h>
#include <sys/sysinfo.h>
static U visible,available;
static void mem(void){struct sysinfo s;sysinfo(&s);visible=(U)s.totalram*s.mem_unit/MB;available=(U)s.freeram*s.mem_unit/MB;}
#define CT CLOCK_MONOTONIC
#endif
static U timer(void){long t[2];clock_gettime(CT,(void*)t);return (U)t[0]*1000000+t[1]/1000;}
static void print(char *s,I n){write(1,s,n);}
static void Sleep(I n){usleep(n*1000);}
static void *take(U size){return malloc(size);}
static void give(void *p,U size){(void)size;free(p);}
#endif
static char buf[256];static int pos;
static void put(U v){if(v>9)put(v/10);buf[pos++]='0'+(v%10);}
static void out(I stage,I rep,U us,U sum){
 mem();pos=0;U row[6]={stage,rep,us,sum,visible,available};
 for(int j=0;j<6;j++){put(row[j]);buf[pos++]=j==5?'\n':' ';}print(buf,pos);
}
static volatile U sink;
#ifndef SIZE
#define SIZE 2048
#endif
static int run(void){
 U size=SIZE*MB;out(0,0,0,0);
 U t=timer();U *p=take(size);if(!p)return 11;
 for(U i=0;i<size/8;i++)p[i]=(i*2654435761u)^(i>>5);
 out(1,0,timer()-t,0);Sleep(3000);
 for(I n=1;n<=5;n++){
  t=timer();U sum=0;
  for(I j=0;j<2;j++){
   for(U i=0;i<size/8;i++)sum+=p[i];
   sink=sum;
  }
  out(2,n,timer()-t,sum);Sleep(1100);
 }
 Sleep(2600);give(p,size);Sleep(200);out(3,0,0,sink);return 0;
}
#ifdef _WIN32
void start(void){ExitProcess(run());}
#else
int main(void){return run();}
#endif
